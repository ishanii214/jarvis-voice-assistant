import io
import math
import struct
import time
import wave

import pytest
import speech_recognition as sr

from core.config import TTSSettings
from voice import speech_to_text
from voice.text_to_speech import TTSError, create_tts

RATE = 16000


def tone(seconds, volume):
    return [
        int(volume * math.sin(2 * math.pi * 300 * i / RATE))
        for i in range(int(seconds * RATE))
    ]


@pytest.fixture
def recording(monkeypatch):
    """Use generated audio instead of the microphone."""

    def install(samples):
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as file:
            file.setnchannels(1)
            file.setsampwidth(2)
            file.setframerate(RATE)
            file.writeframes(struct.pack(f"<{len(samples)}h", *samples))
        source = io.BytesIO(buffer.getvalue())
        monkeypatch.setattr(sr, "Microphone", lambda: sr.AudioFile(source))

    return install


def recognizer(monkeypatch, result):
    heard = []

    def recognize(self, audio, **options):
        heard.append((len(audio.frame_data) / 2 / RATE, options))
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(sr.Recognizer, "recognize_google", recognize, raising=False)
    return heard


SPEECH_WITH_PAUSE = (
    tone(1, 0) + tone(1, 9000) + tone(1.5, 0) + tone(1, 9000) + tone(4, 0)
)


def test_listen_survives_a_pause(monkeypatch, recording):
    recording(SPEECH_WITH_PAUSE)
    heard = recognizer(monkeypatch, "hello")
    assert speech_to_text.listen() == "hello"
    seconds, options = heard[0]
    assert seconds >= 3.5
    assert options["language"] == "en-US"


@pytest.mark.parametrize("error", [sr.UnknownValueError(), sr.RequestError("offline")])
def test_listen_returns_none_when_recognition_fails(monkeypatch, recording, error):
    recording(SPEECH_WITH_PAUSE)
    recognizer(monkeypatch, error)
    assert speech_to_text.listen() is None


def test_listen_without_a_microphone(monkeypatch, capsys):
    def missing():
        raise OSError("No Default Input Device")

    monkeypatch.setattr(sr, "Microphone", missing)
    assert speech_to_text.listen() is None
    assert "Microphone problem" in capsys.readouterr().out


class FakeVoice:
    """Stands in for the Windows voice; each phrase lasts until purged."""

    def __init__(self):
        self.spoken = []
        self.playing = False
        self.endless = False

    def Speak(self, text, flags):
        self.playing = bool(text) and self.endless
        if text:
            self.spoken.append(text)

    def WaitUntilDone(self, milliseconds):
        time.sleep(0.005)
        return not self.playing

    def GetVoices(self):
        return type("Voices", (), {"Count": 0})()


@pytest.fixture
def voice(monkeypatch):
    client = pytest.importorskip("comtypes.client")
    fake = FakeVoice()
    monkeypatch.setattr(client, "CreateObject", lambda *args, **kwargs: fake)
    return fake


@pytest.fixture
def tts(voice):
    speaker = create_tts(TTSSettings("sapi", None, 0))
    yield speaker
    speaker.close()


def wait_for(condition, seconds=2):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.005)


def test_speak_and_wait(tts, voice):
    tts.speak("Hello", wait=True)
    assert voice.spoken == ["Hello"]
    assert not tts.is_speaking


def test_stop_interrupts_speech(tts, voice):
    voice.endless = True
    tts.speak("A long answer")
    wait_for(lambda: voice.playing)
    tts.stop()
    assert not tts.is_speaking
    assert not voice.playing


def test_new_speech_replaces_old(tts, voice):
    voice.endless = True
    tts.speak("Old")
    wait_for(lambda: voice.spoken == ["Old"])
    tts.speak("New")
    wait_for(lambda: voice.spoken == ["Old", "New"])


def test_blank_text_is_ignored(tts, voice):
    tts.speak("  ", wait=True)
    assert voice.spoken == []


def test_speak_after_close(tts):
    tts.close()
    with pytest.raises(TTSError):
        tts.speak("Hello")


def test_unknown_voice_and_provider(voice):
    with pytest.raises(TTSError, match="No voice matches"):
        create_tts(TTSSettings("sapi", "missing", 0))
    with pytest.raises(TTSError, match="Unknown TTS_PROVIDER"):
        create_tts(TTSSettings("nope", None, 0))
