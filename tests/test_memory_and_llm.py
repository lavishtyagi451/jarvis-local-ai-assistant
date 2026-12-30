"""Tests for CommandMemory, OpenRouter response parsing, and command confirmation."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from jarvis.actions.app_registry import AppRegistry
from jarvis.actions.desktop import DesktopActions
from jarvis.actions.router import ActionRouter
from jarvis.actions.web import WebActions
from jarvis.assistant import JarvisAssistant
from jarvis.commands.models import IntentType
from jarvis.commands.parser import CommandParser
from jarvis.config import AssistantConfig
from jarvis.llm import _parse_llm_content
from jarvis.memory import CommandMemory


class RecordingTTS:
    def __init__(self) -> None:
        self.spoken: list[str] = []

    def speak(self, text: str) -> None:
        self.spoken.append(text)


class TestMemoryAndLLM(unittest.TestCase):
    def test_command_memory_persists_aliases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "learned.json"
            mem = CommandMemory(path)
            self.assertTrue(mem.learn("launch my browser", "open chrome"))
            reloaded = CommandMemory(path)
            self.assertEqual(reloaded.resolve("Jarvis, launch my browser!"), "open chrome")

    def test_parse_llm_content_intent(self) -> None:
        resp = _parse_llm_content(
            '{"reply": "Opening YouTube for you, sir.", "intent": "youtube_search", "target": "lofi"}',
            "put on some lofi",
        )
        self.assertEqual(resp.reply, "Opening YouTube for you, sir.")
        self.assertIsNotNone(resp.command)
        assert resp.command is not None
        self.assertEqual(resp.command.intent, IntentType.YOUTUBE_SEARCH)
        self.assertEqual(resp.command.target, "lofi")

    def test_parse_llm_content_disallows_unknown_intent(self) -> None:
        resp = _parse_llm_content(
            '{"reply": "Sure.", "intent": "run_shell", "target": "rm -rf /"}',
            "delete everything",
        )
        self.assertIsNone(resp.command)

    def test_confirmation_prompt_approved_and_cancelled(self) -> None:
        open_url = MagicMock(return_value=True)
        config = AssistantConfig(confirm_commands=True, post_speech_cooldown_seconds=0.0)
        tts = RecordingTTS()
        assistant = JarvisAssistant(
            config=config,
            parser=CommandParser(),
            router=ActionRouter(
                DesktopActions(AppRegistry({})),
                WebActions({"youtube": "https://www.youtube.com"}, open_url_fn=open_url),
            ),
            tts=tts,
        )

        with patch("builtins.input", return_value="no"):
            cancelled = assistant.handle_text_command("open youtube", interactive_voice=False, confirm=True)
        self.assertFalse(cancelled.success)
        self.assertIn("Should I do that command?", tts.spoken)
        open_url.assert_not_called()

        with patch("builtins.input", return_value="yes"):
            approved = assistant.handle_text_command("open youtube", interactive_voice=False, confirm=True)
        self.assertTrue(approved.success)
        open_url.assert_called_once_with("https://www.youtube.com")


if __name__ == "__main__":
    unittest.main()
