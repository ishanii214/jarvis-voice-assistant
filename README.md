# Jarvis Voice Assistant

[![CI](https://github.com/ishanii214/jarvis-voice-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/ishanii214/jarvis-voice-assistant/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12-blue)
![Code style: ruff](https://img.shields.io/badge/style-ruff-000000)

A push-to-talk voice assistant with a browser UI and a terminal mode. It answers
questions from your own documents, names the source file, plans multi-step work,
and **always asks before saving anything**.

![Jarvis web UI](docs/screenshot.jpg)

---

## Features

- **Voice or typed input**, with spoken replies you can interrupt mid-sentence.
- **Document answers** from the files in `sample_docs/`, each with its **source citation**, or a clear "not found".
- **Conversation memory** for follow-up questions and corrections.
- **Multi-step requests** in one go, e.g. *"summarise the leave policy and draft an email to Priya"*.
- **Approval gate:** reminders and email drafts show their details and are saved only after you approve them.
- **Honest reporting:** Jarvis tells you what actually happened, and when a result is uncertain it says so instead of claiming success.
- **Resilient:** transient AI failures (timeouts, rate limits, empty replies) are retried automatically.
- **Swappable models:** switch between Groq, Ollama, OpenAI and Anthropic from `.env`, without touching the engine, tools or UI.
- **Two front-ends, one brain:** the same engine powers the browser UI and the terminal.

---

## Architecture

The assistant **brain** is fully separated from any user interface. A UI only has
to implement the small `Presenter` interface, so new front-ends (web, terminal,
later mobile) reuse the engine, tools, memory and permission rules unchanged.

```mermaid
flowchart LR
    Web[Browser UI] -->|WebPresenter| Engine
    Term[Terminal] -->|ConsolePresenter| Engine
    Engine[JarvisEngine] --> Brain[LLM · memory · planner]
    Engine --> Tools[search · reminders · drafts]
```

---

## Setup

You need Windows, Python 3.12 (the tested version), a microphone, internet access
and a [Groq API key](https://console.groq.com).

```powershell
git clone https://github.com/ishanii214/jarvis-voice-assistant.git
cd jarvis-voice-assistant
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Open `.env` and set `GROQ_API_KEY`. Never commit this file.

If PowerShell blocks the activation script, skip that line and use
`.venv\Scripts\python.exe` in place of `python` below.

---

## Run

### Web app (recommended)

```powershell
python -m uvicorn web.server:app --port 8000
```

Then open **http://localhost:8000**.

- Type a message and press **Send**, or hold **Push to talk** to speak (voice input needs **Chrome or Edge**).
- Replies are spoken aloud; press **Interrupt** to stop.
- Reminders and email drafts appear as an **approval card** — click **Approve** or **Decline**.
- In VS Code: pick the `.venv` interpreter and run the **Jarvis Web** launch config.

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

Try: *"How many days of paid leave do I get?"* or
*"Remind me to call the bank tomorrow at 5 pm."*

To use your own documents, add `.txt` files to `sample_docs/`.

---

## Configuration

All settings live in `.env` (see `.env.example`). The main one:

| Variable | What it does |
|---|---|
| `LLM_PROVIDER` | `groq` (default), `ollama`, `openai` or `anthropic` |
| `<PROVIDER>_API_KEY` | API key for the chosen provider |
| `<PROVIDER>_MODEL` | Override the default model for a provider |
| `SYSTEM_PROMPT` | The assistant's instructions |

Groq is tested live; the other providers have only been tested against a mock server.

---

## Tests & CI

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
```

The tests run offline — no API key, microphone or network needed, and they never
touch your saved items. Every push runs lint (`ruff`), the test suite, and
security checks (`bandit`, `pip-audit`) on GitHub Actions.

---

## Project layout

| Path | Purpose |
|---|---|
| `app/engine.py` | The assistant brain: understand, plan, run tools, report (no I/O) |
| `app/presenter.py` | Interface the engine uses to reach any UI |
| `app/console.py` | Terminal UI and loop |
| `app/main.py` | Wires everything together for the terminal |
| `web/server.py` | FastAPI + WebSocket server over the engine |
| `web/static/` | The browser UI (HTML, CSS, JS) |
| `brain/` | Model providers, conversation memory and action planning |
| `voice/` | Speech-to-text and text-to-speech |
| `tools/` | Document search and local saving |
| `core/` | Settings and logging |
| `tests/` | Automated tests |

---

## Current limitations

- Windows only: speech and terminal key detection use Windows features.
- Interrupting needs a key press (terminal) or a button (web), not your voice.
- Search matches exact words, so "vacation" won't find "leave".
- Reminders don't alert you, and email drafts are never sent.
- Memory is cleared when Jarvis closes.
- Replies are not streamed, so speech starts only once the full answer arrives.

**Privacy:** voice recordings go to Google for transcription. Your messages,
recent conversation and matching document excerpts go to the model provider you
choose. Reminders and drafts are saved on your computer, but their text is part
of the conversation the model sees.

---

## Roadmap

- [ ] **Mac and mobile packaging:** replace the Windows-only speech and key handling, then build installable apps.
- [ ] **Wake word:** start listening on "Jarvis", without a key press.
- [ ] **Real integrations:** calendar, email and reminder alerts, keeping the approval step.
- [ ] **Treat documents as untrusted:** verify citations and guard against prompt injection from document text.
- [ ] **Persistent storage:** move memory and saved items to SQLite.
- [ ] **Model evals and rollback:** score each model on a fixed question set before switching, and return to the last good one if quality drops.
