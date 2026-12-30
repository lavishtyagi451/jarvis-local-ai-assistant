# Jarvis Local Assistant

A modular, offline-first Python desktop voice assistant for Windows that listens for the wake word **"Jarvis"**, responds with local text-to-speech, parses natural language commands, and executes safe everyday desktop tasks without paid APIs or mandatory API keys.

## Features

- **Offline-first voice pipeline**: Local speech-to-text via **Vosk** (`vosk-model-en-us-0.22-lgraph` for high accuracy on CPU), microphone capture via **sounddevice**, and local text-to-speech via **pyttsx3** (Windows SAPI5) enabled in **both voice and interactive text mode**.
- **Wake-word listening state machine**: Continuously waits for `"Jarvis"`, responds with `"Yes, sir."`, handles inline commands (e.g., `"Jarvis, open Chrome"`), asks `"Should I do that command?"` before running desktop/web actions, enforces command timeouts, and prevents self-triggering using microphone buffer clearing and a post-speech cooldown.
- **Self-learning command memory**: Stores user-taught phrase → built-in command aliases in `learned_commands.json` (gitignored) so Jarvis remembers custom phrasings permanently.
- **Optional free LLM brain (OpenRouter)**: Set `OPENROUTER_API_KEY` in your environment to give Jarvis conversational answers and intelligent mapping to safe, allowlisted intents using OpenRouter's free models (zero extra Python packages—uses stdlib `urllib.request`).
- **Keyboard/text fallback**: Full interactive CLI mode (`--mode text`) and single-command mode (`--once`) requiring no microphone or speech model.
- **Safe desktop automation**: Explicit app registry (`config.json`) using `subprocess.Popen` argument lists (`shell=False`)—never executes arbitrary shell commands from spoken input.
- **Web & YouTube search**: Properly URL-encoded Google and YouTube search URLs. Clearly reports when direct playback is unavailable and opens matching YouTube results.
- **Maintainable architecture**: Swappable protocols for `AudioSource`, `SpeechRecognizer`, `TextToSpeech`, and `WakeWordDetector`.
- **Structured logging**: Console + rotating file logging under `logs/jarvis.log`.

## Architecture

```mermaid
flowchart TD
    Entry["main.py (CLI Entry Point)"] --> Config["jarvis/config.py"]
    Entry --> Assistant["jarvis/assistant.py (State Machine)"]
    Assistant --> Audio["jarvis/audio/ (SoundDeviceAudioSource)"]
    Assistant --> Wake["jarvis/speech/wake_word.py"]
    Assistant --> STT["jarvis/speech/stt.py (VoskSpeechRecognizer)"]
    Assistant --> TTS["jarvis/speech/tts.py (Pyttsx3TTS / ConsoleTTS)"]
    Assistant --> Parser["jarvis/commands/parser.py"]
    Parser --> Router["jarvis/actions/router.py"]
    Router --> Desktop["jarvis/actions/desktop.py & app_registry.py"]
    Router --> Web["jarvis/actions/web.py"]
```

## Technology Stack

- **Python 3.11+** (tested on Python 3.13.9 on Windows)
- **Vosk** (`vosk`) — Free, open-source offline speech recognition
- **sounddevice** (`sounddevice`) — Windows-friendly microphone streaming without requiring MSVC build tools
- **pyttsx3** (`pyttsx3`) — Offline local text-to-speech
- **Standard Library**: `argparse`, `dataclasses`, `datetime`, `json`, `logging`, `pathlib`, `re`, `shutil`, `subprocess`, `unittest`, `urllib.parse`, `webbrowser`

## Folder Structure

```text
jarvis-local-assistant/
├── main.py
├── jarvis/
│   ├── __init__.py
│   ├── assistant.py
│   ├── config.py
│   ├── logging_utils.py
│   ├── audio/
│   │   ├── base.py
│   │   └── microphone.py
│   ├── speech/
│   │   ├── base.py
│   │   ├── stt.py
│   │   ├── tts.py
│   │   └── wake_word.py
│   ├── commands/
│   │   ├── models.py
│   │   └── parser.py
│   └── actions/
│       ├── app_registry.py
│       ├── desktop.py
│       ├── router.py
│       └── web.py
├── tests/
│   ├── test_actions.py
│   ├── test_config_and_assistant.py
│   └── test_parser.py
├── config.example.json
├── requirements.txt
├── .gitignore
└── README.md
```

## Windows Installation

1. **Create and activate a virtual environment**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. **Install voice dependencies** (optional for text mode)
   ```powershell
   pip install -r requirements.txt
   ```

3. **Download an offline Vosk model** (required for `--mode voice`)
   - Visit [Vosk Models](https://alphacephei.com/vosk/models) and download `vosk-model-en-us-0.22-lgraph` (~128 MB, recommended for accuracy + CPU speed).
   - Extract it into the project so the path matches:
     ```text
     models/vosk-model-en-us-0.22-lgraph/
     ```

4. **Optional: Enable the free OpenRouter LLM brain**
   ```powershell
   $env:OPENROUTER_API_KEY = "your-free-openrouter-key"
   ```
   When set, Jarvis uses `openrouter_model` (default: `meta-llama/llama-3.3-70b-instruct:free`) to answer general questions and map natural phrasings to safe built-in commands. Never commit your API key.

4. **Create local configuration** (optional)
   ```powershell
   Copy-Item config.example.json config.json
   ```
   Edit `config.json` to add custom application paths or websites. `config.json`, `models/`, and `logs/` are ignored by Git.

## Running the Assistant

**Interactive text mode (no microphone required):**
```powershell
python main.py --mode text
```

**Single command mode:**
```powershell
python main.py --once "Jarvis, what time is it?"
```

**Voice mode (wake-word loop):**
```powershell
python main.py --mode voice
```

**With debug logging or a custom config:**
```powershell
python main.py --mode text --config config.json --debug
```

## Example Commands

- `"Jarvis, open Chrome."`
- `"Jarvis, open Notepad."`
- `"Jarvis, open Calculator."`
- `"Jarvis, open VS Code."`
- `"Jarvis, open YouTube."`
- `"Jarvis, search for Python decorators."`
- `"Jarvis, play lo-fi music on YouTube."`
- `"Jarvis, what time is it?"`
- `"Jarvis, what is today's date?"`
- `"Jarvis, open my Downloads folder."`
- `"Jarvis, stop listening."`

## Running Automated Tests

```powershell
python -m unittest discover -s tests -v
```

All 19 unit tests mock browser, process, microphone, and TTS interactions so they run fast and deterministically without audio hardware.

## Manual Hardware Testing Checklist

- [ ] Install `requirements.txt` and extract `vosk-model-small-en-us-0.15` to `models/`.
- [ ] Run `python main.py --mode voice` and confirm microphone starts without errors.
- [ ] Say `"Jarvis"` and verify spoken acknowledgment (`"Yes? I'm listening."`).
- [ ] Verify saying `"Jarvis"` does not re-trigger on Jarvis's own TTS voice.
- [ ] Test an inline command: `"Jarvis, what time is it?"`.
- [ ] Test silence/timeout returns Jarvis cleanly to wake-word listening.
- [ ] Test `"Jarvis, stop listening."` exits cleanly.

## Known Limitations

- Voice mode requires downloading a Vosk model locally and having a working microphone.
- Direct YouTube autoplay is not performed; Jarvis opens matching YouTube search results and tells the user.
- Wake-word detection uses Vosk transcript keyword matching rather than a dedicated neural wake-word engine.
- Default folder opening uses `explorer.exe` (Windows-first).

## Future Improvements

- Add a dedicated lightweight wake-word engine (e.g., `openWakeWord`).
- Add macOS/Linux folder-opener adapters alongside `explorer.exe`.
- Support user-defined custom command aliases and macros in `config.json`.
- Add continuous integration (GitHub Actions) to run `unittest` on every push.

## Portfolio / Resume Summary

**Jarvis Local Assistant** — *Python, Vosk, sounddevice, pyttsx3, unittest*  
An offline-first Windows desktop voice assistant built with modular, protocol-driven architecture and automated test coverage.

- Engineered a modular Python voice assistant with swappable interfaces for audio capture, offline Vosk speech recognition, wake-word detection, and pyttsx3 text-to-speech, plus a zero-hardware CLI fallback mode.
- Implemented a listening state machine with command timeouts, echo-suppression cooldowns, and microphone buffer clearing to prevent self-triggering on spoken responses.
- Built a safe, configuration-driven desktop app registry and URL-encoded web/YouTube action router without `shell=True`, backed by 19 automated `unittest` tests using mocks.
