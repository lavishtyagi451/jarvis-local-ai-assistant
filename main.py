"""CLI entry point for Jarvis Local Assistant."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from jarvis.actions.app_registry import AppRegistry
from jarvis.actions.desktop import DesktopActions
from jarvis.actions.router import ActionRouter
from jarvis.actions.web import WebActions
from jarvis.assistant import JarvisAssistant
from jarvis.audio.base import AudioError
from jarvis.audio.microphone import SoundDeviceAudioSource
from jarvis.commands.confirmation import ConfirmationPolicy
from jarvis.commands.parser import CommandParser
from jarvis.config import ConfigError, load_config
from jarvis.llm import LMStudioBrain, OllamaBrain, OpenRouterBrain
from jarvis.logging_utils import setup_logging
from jarvis.memory import CapabilityStore, CommandMemory, PreferenceStore
from jarvis.screen.actions import ScreenController
from jarvis.screen.observer import WindowsScreenObserver
from jarvis.speech.base import SpeechError
from jarvis.speech.stt import HybridWhisperVoskRecognizer, VoskSpeechRecognizer
from jarvis.speech.tts import ConsoleTTS, Pyttsx3TTS
from jarvis.speech.wake_word import KeywordWakeWordDetector


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Jarvis Local Assistant")
    parser.add_argument(
        "--mode",
        choices=("text", "voice", "gui"),
        help="Run mode: 'gui' (System Tray + Mini-Bar + Main App), 'voice', or 'text'.",
    )
    parser.add_argument(
        "--config",
        help="Path to JSON configuration file (defaults to config.json if present).",
    )
    parser.add_argument(
        "--once",
        help="Execute a single text command and exit.",
    )
    parser.add_argument(
        "--dev-mode",
        action="store_true",
        help="Enable developer-mode improvement proposals for missing capabilities.",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug logging.",
    )
    return parser


def build_assistant(config, mode: str, use_tts: bool = True) -> JarvisAssistant:  # type: ignore[no-untyped-def]
    registry = AppRegistry(config.apps)
    desktop = DesktopActions(registry)
    web = WebActions(
        websites=config.websites,
        search_engine_url=config.search_engine_url,
        youtube_search_url=config.youtube_search_url,
    )
    observer = WindowsScreenObserver()
    screen = ScreenController(observer=observer)
    router = ActionRouter(desktop, web, screen=screen)
    parser = CommandParser(
        wake_word=config.wake_word,
        known_websites=set(config.websites.keys()),
    )
    wake_detector = KeywordWakeWordDetector(config.wake_word)
    memory = CommandMemory(config.learned_commands_path)
    preferences = PreferenceStore(config.preferences_path)
    capabilities = CapabilityStore(config.capabilities_path)
    confirmation_policy = ConfirmationPolicy(
        confirm_consequential=config.confirm_consequential,
        confirm_all=config.confirm_commands,
    )
    openrouter = OpenRouterBrain(model=config.openrouter_model)
    ollama = OllamaBrain(model=config.ollama_model, enabled=config.ollama_enabled)
    # Prefer local Ollama when explicitly enabled; otherwise use OpenRouter if API key is set.
    primary_llm = ollama if ollama.enabled else openrouter
    fallback_llm = openrouter if ollama.enabled else None

    if mode == "voice":
        tts = Pyttsx3TTS(rate=config.tts_rate, volume=config.tts_volume, blocking=True)
        audio_source = SoundDeviceAudioSource(
            sample_rate=config.sample_rate,
            block_size=config.block_size,
        )
        try:
            recognizer = HybridWhisperVoskRecognizer(
                vosk_model_path=config.vosk_model_path,
                whisper_model_size=config.whisper_model_size,
                sample_rate=config.sample_rate,
                fast_wake_words={config.wake_word, f"hey {config.wake_word}"},
            )
        except SpeechError:
            recognizer = VoskSpeechRecognizer(
                model_path=config.vosk_model_path,
                sample_rate=config.sample_rate,
            )
        return JarvisAssistant(
            config=config,
            parser=parser,
            router=router,
            tts=tts,
            audio_source=audio_source,
            recognizer=recognizer,
            wake_detector=wake_detector,
            memory=memory,
            llm_brain=primary_llm,
            fallback_llm=fallback_llm,
            confirmation_policy=confirmation_policy,
            preferences=preferences,
            capabilities=capabilities,
        )

    tts = Pyttsx3TTS(rate=config.tts_rate, volume=config.tts_volume, blocking=True) if use_tts else ConsoleTTS()
    return JarvisAssistant(
        config=config,
        parser=parser,
        router=router,
        tts=tts,
        wake_detector=wake_detector,
        memory=memory,
        llm_brain=primary_llm,
        fallback_llm=fallback_llm,
        confirmation_policy=confirmation_policy,
        preferences=preferences,
        capabilities=capabilities,
    )


def _load_dotenv(env_path: Path = Path(".env")) -> None:
    """Load key=value pairs from .env into os.environ if not already set."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def main(argv: list[str] | None = None) -> int:
    _load_dotenv()
    args = build_arg_parser().parse_args(argv)
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    if args.dev_mode:
        config.developer_mode = True

    log_level = "DEBUG" if args.debug else config.log_level
    logger = setup_logging(log_file=config.log_file, level=log_level)
    mode = args.mode or config.mode

    if args.once is not None:
        assistant = build_assistant(config, mode="text", use_tts=False)
        result = assistant.handle_command(args.once, confirm=False)
        return 0 if result.success else 1

    try:
        if mode == "gui":
            from jarvis.ui.desktop_app import launch_desktop_ui
            from jarvis.ui.server import JarvisUIHub

            assistant = build_assistant(config, mode="text", use_tts=True)
            openrouter = OpenRouterBrain(model=config.openrouter_model)
            lmstudio = LMStudioBrain()
            ollama = OllamaBrain(model=config.ollama_model, enabled=config.ollama_enabled)
            def _init_voice():
                audio_source = SoundDeviceAudioSource(
                    sample_rate=config.sample_rate,
                    block_size=config.block_size,
                )
                try:
                    recognizer = HybridWhisperVoskRecognizer(
                        vosk_model_path=config.vosk_model_path,
                        whisper_model_size=config.whisper_model_size,
                        sample_rate=config.sample_rate,
                        fast_wake_words={config.wake_word, f"hey {config.wake_word}"},
                    )
                except SpeechError:
                    recognizer = VoskSpeechRecognizer(
                        model_path=config.vosk_model_path,
                        sample_rate=config.sample_rate,
                    )
                return audio_source, recognizer

            hub = JarvisUIHub(
                assistant,
                openrouter=openrouter,
                lmstudio=lmstudio,
                ollama=ollama,
                voice_factory=_init_voice,
            )
            hub.set_mic(True)
            launch_desktop_ui(hub, open_main_on_start=True)
        elif mode == "voice":
            assistant = build_assistant(config, mode="voice", use_tts=True)
            assistant.run_voice_loop()
        else:
            assistant = build_assistant(config, mode="text", use_tts=True)
            assistant.run_text_loop()
    except (AudioError, SpeechError) as exc:
        logger.error("Voice mode unavailable: %s", exc)
        print(f"Error: {exc}", file=sys.stderr)
        print("Tip: Run with '--mode text' to use Jarvis without a microphone or speech model.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
