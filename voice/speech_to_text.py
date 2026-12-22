
import speech_recognition as sr


def listen():
    recognizer = sr.Recognizer()

    with sr.Microphone() as source:
        print("Jarvis is listening... Speak now.")

        recognizer.adjust_for_ambient_noise(source, duration=1)

        audio = recognizer.listen(source)

    try:
        print("Recognizing speech...")

        text = recognizer.recognize_google(audio)

        print("You said:", text)
        return text

    except sr.UnknownValueError:
        print("Sorry, I couldn't understand that.")
        return None

    except sr.RequestError as error:
        print("Speech recognition service error:", error)
        return None


if __name__ == "__main__":
    listen()
