"""Tests for config loading, wake-word detection, and assistant state machine."""

import json
import tempfile
import unittest
from pathlib import Path

from jarvis.actions.app_registry import AppRegistry
from jarvis.actions.desktop import DesktopActions
from jarvis.actions.router import ActionRouter
from jarvis.actions.web import WebActions
from jarvis.assistant import AssistantState, JarvisAssistant
from jarvis.commands.parser import CommandParser
from jarvis.config import AssistantConfig, ConfigError, load_config
from jarvis.speech.wake_word import KeywordWakeWordDetector


class RecordingTTS:
    def __init__(self) -> None:
        self.spoken: list[str] = []

    def speak(self, text: str) -> None:
        self.spoken.append(text)


class TestConfigAndAssistant(unittest.TestCase):
    def test_load_config_from_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "wake_word": "Computer",
                        "mode": "text",
                        "apps": {"mytool": "C:\\Tools\\mytool.exe"},
                    }
                ),
                encoding="utf-8",
            )
            config = load_config(cfg_path)
            self.assertEqual(config.wake_word, "computer")
            self.assertEqual(config.apps["mytool"], ["C:\\Tools\\mytool.exe"])

    def test_load_config_invalid_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "bad.json"
            cfg_path.write_text(json.dumps({"mode": "invalid"}), encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_config(cfg_path)

    def test_wake_word_detector(self) -> None:
        detector = KeywordWakeWordDetector("jarvis")
        self.assertTrue(detector.detect("Jarvis"))
        self.assertTrue(detector.detect("hey jarvis open chrome"))
        self.assertFalse(detector.detect("jarvisian"))
        self.assertEqual(detector.strip_wake_word("Jarvis, open Chrome!"), "open Chrome")

    def test_assistant_state_transitions(self) -> None:
        config = AssistantConfig(post_speech_cooldown_seconds=0.0)
        tts = RecordingTTS()
        assistant = JarvisAssistant(
            config=config,
            parser=CommandParser(),
            router=ActionRouter(DesktopActions(AppRegistry({})), WebActions({})),
            tts=tts,
        )

        self.assertEqual(assistant.state, AssistantState.IDLE)
        result = assistant.handle_text_command("Jarvis, what time is it?")
        self.assertTrue(result.success)
        self.assertEqual(assistant.state, AssistantState.IDLE)
        self.assertTrue(len(tts.spoken) == 1)

        stop_result = assistant.handle_text_command("Jarvis, stop listening.")
        self.assertTrue(stop_result.should_stop)
        self.assertEqual(assistant.state, AssistantState.STOPPED)


if __name__ == "__main__":
    unittest.main()
