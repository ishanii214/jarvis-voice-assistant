import speech_recognition as sr

from core.config import get_settings

START_TIMEOUT = 20
PAUSE_BEFORE_END = 2.0
MAX_PHRASE = 60


def listen() -> str | None:
    settings = get_settings().stt
    recognizer = sr.Recognizer()
    recognizer.pause_threshold = PAUSE_BEFORE_END

    try:
        with sr.Microphone() as source:
            print("Getting ready...")
            recognizer.adjust_for_ambient_noise(source, duration=0.5)
            print("Jarvis is listening... Speak now.")
            audio = recognizer.listen(
                source, timeout=START_TIMEOUT, phrase_time_limit=MAX_PHRASE
            )

        print("Recognizing speech...")
        text = recognizer.recognize_google(
            audio, key=settings.api_key, language=settings.language
        )
        print("You said:", text)
        return text

    except sr.WaitTimeoutError:
        print("I didn't hear anything.")
    except sr.UnknownValueError:
        print("Sorry, I couldn't understand that.")
    except sr.RequestError as error:
        print("Speech recognition service error:", error)
    except (OSError, AttributeError) as error:
        print("Microphone problem:", error)
    return None


if __name__ == "__main__":
    listen()
