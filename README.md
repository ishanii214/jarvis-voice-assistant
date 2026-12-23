# Jarvis Voice Assistant

A push-to-talk voice assistant with a browser UI and a terminal mode. It answers questions from your own documents, names the source file, and asks before saving anything.

## Setup

You need Windows, Python 3.12 (the version tested), a microphone, internet access and a [Groq API key](https://console.groq.com).

```powershell
git clone https://github.com/ishanii214/jarvis-voice-assistant.git
cd jarvis-voice-assistant
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Open `.env` and set `GROQ_API_KEY`. Never commit this file.

If PowerShell blocks the activation script, skip that line and use `.venv\Scripts\python.exe` in place of `python`.

## Run

### Web app (3-panel UI)

```powershell
python -m uvicorn web.server:app --port 8000
```

Open http://localhost:8000. Type a message, or use **Push to talk** (Chrome/Edge).
Replies are spoken aloud, and reminders or email drafts ask for approval first.
In VS Code, pick the `.venv` interpreter and run the **Jarvis Web** launch config.

### Terminal

```powershell
python -m app.main
```

In VS Code, select the `.venv` interpreter and run the **Jarvis** launch config (**F5**).

| When | Do this |
|---|---|
| At the `You` prompt | Press Enter to speak, or type a message |
| While Jarvis is talking | Press any key to interrupt, then correct it |
| When asked to save | Type `y` or `n` |
| To quit | Type `q` at the `You` prompt |

Try: *"How many days of paid leave do I get?"* or *"Remind me to call the bank tomorrow at 5 pm."*

## What works today

- **Voice or typed input**, with spoken replies you can interrupt
- **Document answers** from the `.txt` files in `sample_docs/`, with the source file name, or a clear "not found"
- **Conversation memory** for follow-up questions and corrections
- **Reminders and email drafts**, saved to `data/saved_items.json` only after you approve them
- **Clear errors** when the AI or a tool fails
- **Swappable models:** set `LLM_PROVIDER` in `.env` to `groq`, `ollama`, `openai` or `anthropic`. Groq is tested live; the others have only been tested against a mock server.

To use your own documents, add `.txt` files to `sample_docs/`.

## Tests

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
```

The tests run offline. They need no API key or microphone and never touch your saved items.

## Project layout

| Path | Purpose |
|---|---|
| `app/engine.py` | The assistant brain: understand, plan, run tools, report (no I/O) |
| `app/presenter.py` | Interface the engine uses to reach any UI |
| `app/console.py` | Terminal UI and loop |
| `app/main.py` | Wires everything together for the terminal |
| `web/` | FastAPI server and the browser UI |
| `brain/` | Model providers, conversation memory and action planning |
| `voice/` | Speech-to-text and text-to-speech |
| `tools/` | Document search and local saving |
| `core/` | Settings and logging |
| `tests/` | Automated tests |

## Current limitations

- Windows only: speech and key detection use Windows features
- Interrupting needs a key press, not your voice
- Search matches exact words, so "vacation" won't find "leave"
- Reminders don't alert you, and email drafts are never sent
- Memory is cleared when Jarvis closes
- Replies are not streamed, so speech starts only once the full answer arrives

**Privacy:** voice recordings go to Google for transcription. Your messages, recent conversation and matching document excerpts go to the model provider you choose. Reminders and drafts are saved on your computer, but their text is part of the conversation the model sees.

## Next milestones

- [ ] **Mac and mobile packaging:** replace the Windows-only speech and key handling, then build installable apps
- [ ] **Wake word:** start listening on "Jarvis", without a key press
- [ ] **Real integrations:** calendar, email and reminder alerts, keeping the approval step
- [ ] **Model evals and rollback:** score each model on a fixed question set before switching, and return to the last good one if quality drops
