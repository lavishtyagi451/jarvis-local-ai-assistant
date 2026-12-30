"""Tests for the Jarvis UI hub, LM Studio provider, and FastAPI endpoints."""

import unittest

from jarvis.actions.app_registry import AppRegistry
from jarvis.actions.desktop import DesktopActions
from jarvis.actions.router import ActionRouter
from jarvis.actions.web import WebActions
from jarvis.assistant import JarvisAssistant
from jarvis.commands.parser import CommandParser
from jarvis.config import AssistantConfig
from jarvis.llm import LMStudioBrain
from jarvis.ui.server import JarvisUIHub, create_app


class RecordingTTS:
    def __init__(self) -> None:
        self.spoken: list[str] = []

    def speak(self, text: str) -> None:
        self.spoken.append(text)


class TestUIHubAndLMStudio(unittest.TestCase):
    def setUp(self) -> None:
        self.tts = RecordingTTS()
        self.assistant = JarvisAssistant(
            config=AssistantConfig(confirm_commands=False, post_speech_cooldown_seconds=0.0),
            parser=CommandParser(),
            router=ActionRouter(DesktopActions(AppRegistry({})), WebActions({})),
            tts=self.tts,
        )
        self.lmstudio = LMStudioBrain(enabled=False)
        self.hub = JarvisUIHub(self.assistant, lmstudio=self.lmstudio)

    def test_run_command_records_history_and_returns_reply(self) -> None:
        result = self.hub.run_command("what time is it?")
        self.assertTrue(result["ok"])
        self.assertEqual(len(self.hub.history), 2)
        self.assertEqual(self.hub.history[0]["role"], "user")
        self.assertEqual(self.hub.history[1]["role"], "assistant")

    def test_switch_model_provider(self) -> None:
        res = self.hub.set_provider("lmstudio")
        self.assertEqual(res["active_provider"], "lmstudio")
        self.assertTrue(self.lmstudio.enabled)

        res2 = self.hub.set_provider("offline")
        self.assertEqual(res2["active_provider"], "offline")
        self.assertIsNone(self.assistant.llm_brain)

    def test_clear_history_and_snapshot(self) -> None:
        self.hub.run_command("what is today's date?")
        self.hub.clear_history()
        snap = self.hub.snapshot()
        self.assertEqual(snap["history"], [])
        self.assertIn("screen", snap)

    def test_fastapi_routes_registered(self) -> None:
        app = create_app(self.hub)
        paths = {route.path for route in app.routes}
        self.assertIn("/", paths)
        self.assertIn("/mini", paths)
        self.assertIn("/api/state", paths)
        self.assertIn("/api/command", paths)
        self.assertIn("/ws", paths)


if __name__ == "__main__":
    unittest.main()
