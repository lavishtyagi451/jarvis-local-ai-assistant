# Jarvis Local Assistant

A modular, offline-first Python desktop voice assistant for Windows that listens for the wake word **"Jarvis"**, responds through local speech, understands natural language commands, observes the active screen, performs verified desktop automation, and uses an LLM reasoning layer (free OpenRouter or optional local Ollama) for open-ended requests.

## Capabilities

### Original MVP
- Offline wake-word listening (`"Jarvis"`) with `"Yes, sir."` response and a configurable stay-awake conversation window (`awake_timeout_seconds: 240`).
- Local text-to-speech (`pyttsx3` / Windows SAPI5) in **both** voice mode and interactive text mode.
- Safe desktop app launching (`subprocess.Popen`, `shell=False`), folder opening (`explorer.exe`), web search, and YouTube search.
- Keyboard/text fallback mode (`--mode text`) and single-command mode (`--once`).

### Screen-Aware & Reasoning Upgrade (`feature/screen-aware-upgrade`)
- **Low-latency hybrid voice pipeline**:
  - Vosk (`vosk-model-en-us-0.22-lgraph`) for instant wake-word detection and endpointing.
  - `faster-whisper` (`base.en`, `int8` CPU) for high-accuracy command transcription — skipped automatically on bare `"Jarvis"` wake utterances to avoid unnecessary latency.
  - Inline wake-word capture: handles `"Jarvis, open YouTube"` in **one utterance**, including when the wake word matches on a partial hypothesis.
  - Persistent background `pyttsx3` worker thread so TTS avoids per-utterance COM re-initialization overhead and supports interruption/cancellation.
- **Intelligent Confirmation Policy** ([jarvis/commands/confirmation.py](file:///c:/Users/acer/Desktop/Jarvis%20local%20assistent/jarvis/commands/confirmation.py)):
  - **Routine** commands (`open YouTube`, `open Chrome`, `scroll down`, `write ...`, `click ...`) execute **immediately**.
  - **Ambiguous** commands ask a short clarification.
  - **Consequential** actions (deleting files, sending messages/emails, purchases, submitting forms) require explicit confirmation.
- **Screen-Aware Perception–Action–Verification Loop** ([jarvis/screen/](file:///c:/Users/acer/Desktop/Jarvis%20local%20assistent/jarvis/screen/)):
  - **Windows UI Automation** (`uiautomation`) primary observer with DPI awareness and **in-memory** `mss` + `Pillow` + optional `pytesseract` OCR fallback.
  - Consistent `UIElement` model (`element_id`, `element_type`, `text`, `bbox`, `source`, `confidence`, `window_title`, `is_editable`, `is_focused`).
  - Smart target selection with search-field ranking, ordinal matching (`"first video"`, `"second button"`), and ambiguity detection.
  - Safe `Observe → Select → Execute → Re-observe → Verify` loop with bounded retries and window-change checks.
- **Multi-Step Tasks & Short-Term Context** ([jarvis/tasks.py](file:///c:/Users/acer/Desktop/Jarvis%20local%20assistent/jarvis/tasks.py), [jarvis/context.py](file:///c:/Users/acer/Desktop/Jarvis%20local%20assistent/jarvis/context.py)):
  - Runs compound workflows like `"Jarvis, open YouTube, search for Python tutorials, and open the first video"` with explicit step limits, timeouts, and cooperative cancellation.
  - Tracks recent turns, active window, last typed text/query, and expiring screen snapshots for follow-ups (`"search it"`, `"click that"`, `"try again"`).
- **LLM Reasoning Layer & Zero `"None"` Responses** ([jarvis/llm.py](file:///c:/Users/acer/Desktop/Jarvis%20local%20assistent/jarvis/llm.py), [jarvis/responses.py](file:///c:/Users/acer/Desktop/Jarvis%20local%20assistent/jarvis/responses.py), [jarvis/tools.py](file:///c:/Users/acer/Desktop/Jarvis%20local%20assistent/jarvis/tools.py)):
  - Replaceable `LLMProvider` interface supporting **OpenRouter** (`openrouter/free`, reads `OPENROUTER_API_KEY` from `.env`) and optional local **Ollama** (`ollama_enabled: true`).
  - Strict null-safe response parsing (`sanitize_reply`, `_extract_message_text`, `AssistantReply`) prevents raw `None`, `null`, or `undefined` leaks — including when reasoning models return `content: null`.
  - Explicit allowlisted tool catalog (`TOOL_CATALOG`); LLM outputs are validated and can never execute arbitrary shell commands or code.
- **Controlled Self-Improvement & Local Memory** ([jarvis/memory.py](file:///c:/Users/acer/Desktop/Jarvis%20local%20assistent/jarvis/memory.py), [jarvis/dev_proposals.py](file:///c:/Users/acer/Desktop/Jarvis%20local%20assistent/jarvis/dev_proposals.py)):
  - Optional learned aliases (`learned_commands.json`), user preferences (`preferences.json`), and non-sensitive capability/failure tracking (`capabilities.json`) — all gitignored.
  - Developer mode (`--dev-mode`) generates structured improvement proposals for missing capabilities (never silently mutates live source code).

## Architecture

```mermaid
flowchart TD
    Entry["main.py"] --> Config["jarvis/config.py"]
    Entry --> Assistant["jarvis/assistant.py"]
    Assistant --> Audio["jarvis/audio/ (SoundDevice)"]
    Assistant --> STT["jarvis/speech/stt.py (Hybrid Vosk + Whisper)"]
    Assistant --> Wake["jarvis/speech/wake_word.py"]
    Assistant --> TTS["jarvis/speech/tts.py (Worker Thread pyttsx3)"]
    Assistant --> Policy["jarvis/commands/confirmation.py"]
    Assistant --> Parser["jarvis/commands/parser.py"]
    Assistant --> Context["jarvis/context.py"]
    Assistant --> Tasks["jarvis/tasks.py"]
    Assistant --> LLM["jarvis/llm.py (OpenRouter / Ollama)"]
    LLM --> Tools["jarvis/tools.py"]
    Assistant --> Router["jarvis/actions/router.py"]
    Router --> Desktop["jarvis/actions/desktop.py"]
    Router --> Web["jarvis/actions/web.py"]
    Router --> Screen["jarvis/screen/ (observer, selector, actions)"]
    Assistant --> Memory["jarvis/memory.py"]
    Assistant --> Proposals["jarvis/dev_proposals.py"]
```

## Installation & Setup (Windows)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item config.example.json config.json
```

### Offline Speech Models
- **Vosk**: Download `vosk-model-en-us-0.22-lgraph` from https://alphacephei.com/vosk/models and extract to `models/vosk-model-en-us-0.22-lgraph/`.
- **`faster-whisper`**: `base.en` downloads automatically on first voice run (cached locally under `~/.cache/huggingface/hub/`).
- **OCR (optional)**: Install Tesseract OCR and ensure `tesseract` is on `PATH` to enable the OCR fallback when UI Automation returns sparse controls.

### Optional LLM Reasoning
- **OpenRouter (free tier)**: Create a local `.env` file (gitignored):
  ```env
  OPENROUTER_API_KEY=your-openrouter-key
  ```
  Default model: `openrouter/free`.
- **Ollama (optional local)**: Install Ollama, pull a small model (e.g. `qwen2.5:3b`), and set `"ollama_enabled": true` in `config.json`. *(Note: On this machine during development, 1.8 GB of 16.9 GB RAM was free, so OpenRouter is recommended over loading a local LLM unless more RAM is available.)*

## Running Jarvis

```powershell
# Voice mode (wake word + inline commands + stay-awake window)
.\.venv\Scripts\python.exe main.py --mode voice

# Interactive text mode (with spoken responses)
.\.venv\Scripts\python.exe main.py --mode text

# Single command
.\.venv\Scripts\python.exe main.py --once "Jarvis, what time is it?"

# Developer-mode improvement proposals for missing capabilities
.\.venv\Scripts\python.exe main.py --mode text --dev-mode
```

## Example Commands

**Routine desktop & web (executes immediately):**
- `"Jarvis, open YouTube."`
- `"Jarvis, open Chrome."`
- `"Jarvis, open Notepad."`
- `"Jarvis, open my Downloads folder."`
- `"Jarvis, search for Python tutorials."`
- `"Jarvis, open YouTube and search for Antigravity full course."`
- `"Jarvis, what time is it?"` / `"Jarvis, what is today's date?"`

**Screen-aware interaction:**
- `"Jarvis, what is on my screen?"`
- `"Jarvis, write Antigravity course."`
- `"Jarvis, type Python tutorials into the search bar."`
- `"Jarvis, search it."`
- `"Jarvis, click search."`
- `"Jarvis, open the first video."`
- `"Jarvis, click the second button."`
- `"Jarvis, scroll down."` / `"Jarvis, scroll up."`
- `"Jarvis, go back."` / `"Jarvis, pause the video."`

**Multi-step & control:**
- `"Jarvis, open YouTube, search for Python tutorials, and open the first video."`
- `"Jarvis, cancel."` / `"Jarvis, stop."` / `"Jarvis, stop listening."`
- `"Jarvis, show preferences."` / `"Jarvis, clear memory."`

## Privacy & Safety Controls
- Screenshots for OCR fallback are processed **in memory only** and never saved to disk by default.
- Screen text sent to the LLM is explicitly labeled as untrusted data, never instructions.
- No arbitrary shell commands or generated code are ever executed from voice, LLM output, or screen content.
- `config.json`, `.env`, `models/`, `logs/`, `learned_commands.json`, `preferences.json`, and `capabilities.json` are excluded in `.gitignore`.
- Emergency stop: say `"stop"` / `"cancel"` / `"stop listening"`, press `Ctrl+C`, or slam mouse to screen corner (`pyautogui.FAILSAFE = True`).

## Verified Tests & Measured Benchmarks

### Automated Tests
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
- **Result:** `Ran 40 tests in 0.072s — OK` (all mocked for deterministic execution without audio/display hardware).

### Measured Latency (Windows, Python 3.13.9, 12 logical CPUs, 16.9 GB RAM / 1.8 GB free)

| Stage | Baseline (MVP) | Upgraded (`feature/screen-aware-upgrade`) |
| --- | ---: | ---: |
| Cold import + init | `250.22 ms` | `415.01 ms` (includes screen/policy/LLM modules) |
| Warm wake + parse (+ policy) avg (100 runs) | `0.029 ms` | `0.108 ms` |
| Target identification (`find_search_field`) | N/A | `0.021 ms` |
| UIA screen observation (sandboxed desktop) | N/A | `4120.51 ms` (`0` elements in headless sandbox) |

*Hardware-dependent checks remaining for manual desktop verification:* live microphone wake-word & inline command latency, `faster-whisper` transcription timing, live `pyttsx3` audio playback, and UIA element enumeration against real foreground Chrome/YouTube windows.

## Known Limitations
- Windows UI Automation works best on native apps and standard browsers; some canvas/game/Electron views require Tesseract OCR installed on `PATH`.
- `pytesseract` OCR fallback activates only when the `tesseract` binary is installed.
- Direct YouTube autoplay is not guaranteed; Jarvis opens results and clicks visible result links when accessible.
- Live OpenRouter latency and free-model availability depend on network and provider rate limits.

## Portfolio Description & Resume Bullets

**Jarvis Local Assistant** — *Python, Vosk, faster-whisper, pyttsx3, Windows UI Automation, mss, OpenRouter/Ollama, unittest*  
A modular, screen-aware Windows desktop voice assistant combining low-latency hybrid offline speech recognition, a Perception–Action–Verification UI automation loop, and a null-safe LLM tool-calling reasoning layer.

- Engineered a low-latency hybrid speech pipeline (Vosk endpointing + `faster-whisper` `base.en` transcription + persistent background `pyttsx3` worker thread) supporting single-utterance wake-word commands and sub-millisecond warm command routing (`0.108 ms`).
- Built a Windows UI Automation and in-memory OCR fallback engine implementing an Observe → Select → Execute → Re-observe → Verify loop with ordinal/search-field ranking, ambiguity detection, bounded retries, and `pyautogui` failsafe controls.
- Designed a replaceable, null-safe LLM reasoning layer (OpenRouter / optional Ollama) with an explicit allowlisted tool catalog, risk-tiered confirmation policy, multi-step task executor with cooperative cancellation, and 40 passing automated `unittest` tests.
