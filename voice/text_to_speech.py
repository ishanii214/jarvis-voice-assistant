import gc
import logging
import queue
import threading
from abc import ABC, abstractmethod

from core.config import TTSSettings, get_settings

logger = logging.getLogger(__name__)


class TTSError(RuntimeError):
    pass


class TTSProvider(ABC):
    @abstractmethod
    def speak(self, text: str, wait: bool = False) -> None:
        """Speak text, replacing anything already being spoken."""

    @abstractmethod
    def stop(self) -> None:
        """Interrupt speech immediately. Safe to call from any thread."""

    @property
    @abstractmethod
    def is_speaking(self) -> bool: ...

    def close(self) -> None:
        self.stop()


class _Utterance:
    def __init__(self, text: str):
        self.text = text
        self.cancelled = threading.Event()
        self.done = threading.Event()


class SapiTTS(TTSProvider):
    """Offline Windows voices. One worker thread owns the COM voice object."""

    _ASYNC = 1
    _PURGE = 2
    _NOT_XML = 16
    _POLL_MS = 50

    def __init__(self, settings: TTSSettings):
        self._settings = settings
        self._queue: queue.Queue[_Utterance | None] = queue.Queue()
        self._lock = threading.Lock()
        self._current: _Utterance | None = None
        self._closed = False
        self._ready = threading.Event()
        self._startup_error: Exception | None = None
        try:
            # Importing here keeps comtypes' own COM startup and exit on one thread.
            import comtypes.client  # noqa: F401
        except ImportError as error:
            raise TTSError(f"Could not start speech: {error}") from error
        self._thread = threading.Thread(target=self._run, name="tts", daemon=True)
        self._thread.start()
        self._ready.wait()
        if self._startup_error:
            raise TTSError(
                f"Could not start speech: {self._startup_error}"
            ) from self._startup_error

    def speak(self, text: str, wait: bool = False) -> None:
        if not text.strip():
            return
        utterance = _Utterance(text)
        with self._lock:
            if self._closed:
                raise TTSError("Speech has been closed")
            if self._current:
                self._current.cancelled.set()
            self._current = utterance
            self._queue.put(utterance)
        if wait:
            # Short waits keep Ctrl+C responsive on Windows.
            while not utterance.done.wait(0.1):
                pass

    def stop(self) -> None:
        with self._lock:
            current = self._current
            if current:
                current.cancelled.set()
        if current:
            current.done.wait(1)

    @property
    def is_speaking(self) -> bool:
        with self._lock:
            return self._current is not None and not self._current.done.is_set()

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if self._current:
                self._current.cancelled.set()
            self._queue.put(None)
        self._thread.join(2)

    def _run(self) -> None:
        import comtypes.client

        try:
            comtypes.CoInitialize()
        except Exception as error:
            self._startup_error = error
            self._ready.set()
            return
        try:
            self._serve(comtypes.client)
        finally:
            # Speech objects must be released before this thread's COM shuts down.
            gc.collect()
            comtypes.CoUninitialize()

    def _serve(self, com_client) -> None:
        try:
            voice = com_client.CreateObject("SAPI.SpVoice", dynamic=True)
            self._configure(voice)
        except Exception as error:
            self._startup_error = TTSError(str(error))
            return
        finally:
            self._ready.set()

        while (utterance := self._queue.get()) is not None:
            try:
                self._play(voice, utterance)
            except Exception:
                logger.exception("Speech failed")
            finally:
                utterance.done.set()

    def _configure(self, voice) -> None:
        voice.Rate = max(-10, min(10, self._settings.rate))
        if not self._settings.voice:
            return
        voices = voice.GetVoices()
        available = [voices.Item(i) for i in range(voices.Count)]
        for candidate in available:
            if self._settings.voice.lower() in candidate.GetDescription().lower():
                voice.Voice = candidate
                return
        names = ", ".join(v.GetDescription() for v in available)
        raise TTSError(f"No voice matches {self._settings.voice!r}. Available: {names}")

    def _play(self, voice, utterance: _Utterance) -> None:
        if utterance.cancelled.is_set():
            return
        voice.Speak(utterance.text, self._ASYNC | self._NOT_XML)
        while not voice.WaitUntilDone(self._POLL_MS):
            if utterance.cancelled.is_set():
                voice.Speak("", self._ASYNC | self._PURGE)
                return


PROVIDERS: dict[str, type[TTSProvider]] = {"sapi": SapiTTS}


def create_tts(settings: TTSSettings | None = None) -> TTSProvider:
    settings = settings or get_settings().tts
    try:
        provider = PROVIDERS[settings.provider]
    except KeyError:
        raise TTSError(
            f"Unknown TTS_PROVIDER {settings.provider!r}. "
            f"Available: {', '.join(sorted(PROVIDERS))}"
        ) from None
    return provider(settings)
