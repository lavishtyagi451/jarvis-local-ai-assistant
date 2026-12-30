"""Tests for PromptEnhancer query cleaning, mode framing, and context injection."""

import unittest

from jarvis.context import SessionContext
from jarvis.prompt_enhancer import PromptEnhancer


class TestPromptEnhancer(unittest.TestCase):
    def setUp(self) -> None:
        self.enhancer = PromptEnhancer("jarvis")

    def test_cleans_wake_word_and_fillers(self) -> None:
        cleaned = self.enhancer.clean_text("Hey Jarvis, uh, basically who is Albert Einstein?")
        self.assertEqual(cleaned, "who is Albert Einstein?")

    def test_classifies_qa_vs_action_vs_followup(self) -> None:
        ctx = SessionContext()
        self.assertEqual(self.enhancer.classify_mode("who is the prime minister of india?", ctx), "qa")
        self.assertEqual(self.enhancer.classify_mode("click the second video", ctx), "action")
        ctx.last_failure_reason = "The search field wasn't visible."
        self.assertEqual(self.enhancer.classify_mode("why didn't that work?", ctx), "followup")

    def test_enhance_injects_context_and_screen(self) -> None:
        ctx = SessionContext()
        ctx.active_window_title = "YouTube - Chrome"
        enhanced = self.enhancer.enhance(
            "Jarvis, um open the second one",
            context=ctx,
            screen_summary="Active window: YouTube - Chrome",
        )
        self.assertIn("Task framing:", enhanced.formatted_prompt)
        self.assertIn("YouTube - Chrome", enhanced.formatted_prompt)
        self.assertIn("Optimized user request: open the second one", enhanced.formatted_prompt)


if __name__ == "__main__":
    unittest.main()
