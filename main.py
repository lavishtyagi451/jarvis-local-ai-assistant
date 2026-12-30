"""CLI entry point for Jarvis Local Assistant."""

from __future__ import annotations

import argparse
import sys

from jarvis.actions.app_registry import AppRegistry
from jarvis.actions.desktop import DesktopActions
from jarvis.actions.router import ActionRouter
from jarvis.actions.web import WebActions
from jarvis.assistant import JarvisAssistant
from jarvis.audio.base import AudioError
from jarvis.audio.microphone import SoundDeviceAudioSource
from jarvis.commands.parser import CommandParser
from jarvis.config import ConfigError, load_config
from jarvis.llm import OpenRouterBrain
from jarvis.logging_utils import setup_logging
from jarvis.memory import CommandMemory
from jarvis.speech.base import SpeechError
from jarvis.speech.stt import VoskSpeechRecognizer
from jarvis.speech.tts import ConsoleTTS, Pyttsx3TTS
from jarvis.speech.wake_word import KeywordWakeWordDetector


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Jarvis Local Assistant")
    parser.add_argument(
        "--mode",
        choices=("text", "voice"),
        help="Run mode: 'text' (keyboard fallback) or 'voice' (wake-word loop).",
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
    router = ActionRouter(desktop, web)
    parser = CommandParser(
        wake_word=config.wake_word,
        known_websites=set(config.websites.keys()),
    )
    wake_detector = KeywordWakeWordDetector(config.wake_word)
    memory = CommandMemory(config.learned_commands_path)
    llm_brain = OpenRouterBrain(model=config.openrouter_model)

    if mode == "voice":
        tts = Pyttsx3TTS(rate=config.tts_rate, volume=config.tts_volume)
        audio_source = SoundDeviceAudioSource(
            sample_rate=config.sample_rate,
            block_size=config.block_size,
        )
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
            llm_brain=llm_brain,
        )

    tts = Pyttsx3TTS(rate=config.tts_rate, volume=config.tts_volume) if use_tts else ConsoleTTS()
    return JarvisAssistant(
        config=config,
        parser=parser,
        router=router,
        tts=tts,
        wake_detector=wake_detector,
        memory=memory,
        llm_brain=llm_brain,
    )


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    log_level = "DEBUG" if args.debug else config.log_level
    logger = setup_logging(log_file=config.log_file, level=log_level)
    mode = args.mode or config.mode

    if args.once is not None:
        assistant = build_assistant(config, mode="text", use_tts=False)
        result = assistant.handle_text_command(args.once, confirm=False)
        return 0 if result.success else 1

    try:
        # Speak responses in BOTH voice mode and interactive text mode.
        assistant = build_assistant(config, mode=mode, use_tts=True)
        if mode == "voice":
            assistant.run_voice_loop()
        else:
            assistant.run_text_loop()
    except (AudioError, SpeechError) as exc:
        logger.error("Voice mode unavailable: %s", exc)
        print(f"Error: {exc}", file=sys.stderr)
        print("Tip: Run with '--mode text' to use Jarvis without a microphone or speech model.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
