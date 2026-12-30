"""Tests for None-elimination, LLM tool validation, multi-step tasks, context, and proposals."""

import tempfile
import unittest
from pathlib import Path

from jarvis.actions.app_registry import AppRegistry
from jarvis.actions.desktop import DesktopActions
from jarvis.actions.router import ActionRouter
from jarvis.actions.web import WebActions
from jarvis.assistant import JarvisAssistant
from jarvis.commands.models import IntentType, ParsedCommand
from jarvis.commands.parser import CommandParser
from jarvis.config import AssistantConfig
from jarvis.context import SessionContext
from jarvis.dev_proposals import generate_improvement_proposal
from jarvis.llm import _extract_message_text, _parse_llm_content
from jarvis.memory import CapabilityStore, PreferenceStore
from jarvis.responses import AssistantReply, ResponseStatus, sanitize_reply
from jarvis.screen.models import BoundingBox, ScreenObservation, UIElement
from jarvis.tasks import TaskExecutor, decompose_multi_step_command


class RecordingTTS:
    def __init__(self) -> None:
        self.spoken: list[str] = []

    def speak(self, text: str) -> None:
        self.spoken.append(text)


class FakeAudio:
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = list(chunks)

    def start(self) -> None:
        pass

    def read(self, timeout: float = 0.3) -> bytes | None:
        return self._chunks.pop(0) if self._chunks else None

    def clear_buffer(self) -> None:
        pass

    def stop(self) -> None:
        pass


class FakeRecognizer:
    """Simulates partial wake-word match followed by full finalized utterance."""

    def __init__(self) -> None:
        self.step = 0

    def accept_audio(self, pcm_bytes: bytes) -> str | None:
        self.step += 1
        if self.step == 1:
            return None  # wake word only in partial result
        if self.step == 2:
            return "Jarvis, stop listening"
        return None

    def partial_result(self) -> str:
        return "jarvis" if self.step == 1 else ""

    def reset(self) -> None:
        pass


class TestReasoningAndTasks(unittest.TestCase):
    def test_sanitize_reply_never_returns_none_strings(self) -> None:
        for bad in (None, "", "None", "null", "undefined", "  NONE  "):
            self.assertEqual(sanitize_reply(bad, "Fallback."), "Fallback.")

    def test_extract_message_text_handles_null_content(self) -> None:
        body = {"choices": [{"message": {"content": None, "reasoning": 'Thinking... {"reply": "Narendra Modi is the PM.", "intent": "none"}'}}]}
        extracted = _extract_message_text(body)
        self.assertIsNotNone(extracted)
        parsed = _parse_llm_content(extracted, "who is the pm of india")
        self.assertEqual(parsed.reply, "Narendra Modi is the PM.")

    def test_parse_llm_content_multi_step_and_null_reply(self) -> None:
        raw = '{"reply": null, "intent": "multi_step", "steps": [{"intent": "open_website", "target": "youtube"}, {"intent": "scroll", "target": "down"}, {"intent": "exec_shell", "target": "bad"}]}'
        resp = _parse_llm_content(raw, "open youtube and scroll")
        self.assertNotIn("none", resp.reply.lower().split())
        self.assertEqual(len(resp.steps), 2)
        self.assertEqual(resp.steps[0].intent, IntentType.OPEN_WEBSITE)

    def test_decompose_multi_step_command(self) -> None:
        parser = CommandParser()
        steps = decompose_multi_step_command(
            "Jarvis, open YouTube, search for Python tutorials, and open the first video",
            parser.parse,
        )
        self.assertEqual(len(steps), 3)
        self.assertEqual(steps[0].intent, IntentType.OPEN_WEBSITE)
        self.assertEqual(steps[1].intent, IntentType.WEB_SEARCH)
        self.assertEqual(steps[2].intent, IntentType.CLICK_ELEMENT)

    def test_task_executor_cancellation(self) -> None:
        executor = TaskExecutor(sleep_fn=lambda _: None)
        cmds = [
            ParsedCommand(IntentType.GET_TIME, "time", "time"),
            ParsedCommand(IntentType.GET_DATE, "date", "date"),
        ]

        def runner(cmd: ParsedCommand) -> AssistantReply:
            executor.cancel()
            return AssistantReply(ResponseStatus.COMPLETED, "First done.")

        result = executor.run(cmds, step_runner=runner)
        self.assertEqual(result.status, ResponseStatus.CANCELLED)
        self.assertEqual(result.completed_steps, 1)

    def test_session_context_staleness_and_preferences(self) -> None:
        ctx = SessionContext(screen_ttl_seconds=0.0)
        obs = ScreenObservation("YouTube", 1, [UIElement("e1", "button", "Play", BoundingBox(0, 0, 10, 10), "uia")], timestamp=0.0)
        ctx.update_screen(obs, obs.elements[0])
        self.assertIsNone(ctx.get_fresh_screen())

        with tempfile.TemporaryDirectory() as tmp:
            prefs = PreferenceStore(Path(tmp) / "prefs.json")
            self.assertIn("preferred_browser", prefs.inspect_summary())
            caps = CapabilityStore(Path(tmp) / "caps.json")
            self.assertEqual(caps.record_missing("tab management"), 1)

    def test_improvement_proposal_for_tabs(self) -> None:
        prop = generate_improvement_proposal("organize my open browser tabs")
        self.assertIn("tab", prop.missing_capability.lower())
        self.assertTrue(len(prop.affected_modules) >= 2)

    def test_inline_wake_word_from_partial_result(self) -> None:
        tts = RecordingTTS()
        config = AssistantConfig(post_speech_cooldown_seconds=0.0, awake_timeout_seconds=0.5)
        assistant = JarvisAssistant(
            config=config,
            parser=CommandParser(),
            router=ActionRouter(DesktopActions(AppRegistry({})), WebActions({})),
            tts=tts,
            audio_source=FakeAudio([b"1", b"2"]),
            recognizer=FakeRecognizer(),
        )
        assistant.run_voice_loop()
        # Should execute "stop listening" directly without saying "Yes, sir." and forcing a repeat.
        self.assertFalse(any("Yes, sir." in msg for msg in tts.spoken))
        self.assertTrue(any("Stopping now" in msg for msg in tts.spoken))


if __name__ == "__main__":
    unittest.main()
