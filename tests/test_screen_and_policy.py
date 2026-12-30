"""Tests for ConfirmationPolicy, screen element selection, and verified ScreenController actions."""

import unittest
from unittest.mock import MagicMock

from jarvis.commands.confirmation import ConfirmationPolicy, RiskLevel
from jarvis.commands.models import IntentType, ParsedCommand
from jarvis.commands.parser import CommandParser
from jarvis.responses import ResponseStatus
from jarvis.screen.actions import ScreenController
from jarvis.screen.models import BoundingBox, ScreenObservation, UIElement
from jarvis.screen.selector import find_search_field, select_element


def _make_obs(elements: list[UIElement], title: str = "YouTube - Chrome", hwnd: int = 100) -> ScreenObservation:
    return ScreenObservation(window_title=title, window_hwnd=hwnd, elements=elements, screen_width=1920, screen_height=1080)


class TestConfirmationPolicy(unittest.TestCase):
    def test_routine_commands_execute_immediately(self) -> None:
        policy = ConfirmationPolicy(confirm_consequential=True, confirm_all=False)
        parser = CommandParser()
        for phrase in [
            "Jarvis, open YouTube.",
            "Jarvis, open Chrome.",
            "Jarvis, open Notepad.",
            "Jarvis, search for Python tutorials.",
            "Jarvis, scroll down.",
            "Jarvis, write Antigravity course.",
            "Jarvis, click search.",
        ]:
            cmd = parser.parse(phrase)
            decision = policy.evaluate(cmd)
            self.assertEqual(decision.level, RiskLevel.ROUTINE, f"Expected ROUTINE for '{phrase}'")

    def test_consequential_command_requires_confirmation(self) -> None:
        policy = ConfirmationPolicy(confirm_consequential=True, confirm_all=False)
        cmd = ParsedCommand(IntentType.OPEN_APP, "permanently delete all files", "permanently delete all files", target="files")
        decision = policy.evaluate(cmd)
        self.assertEqual(decision.level, RiskLevel.CONSEQUENTIAL)
        self.assertTrue(decision.needs_confirmation)

    def test_missing_target_is_ambiguous(self) -> None:
        policy = ConfirmationPolicy()
        cmd = ParsedCommand(IntentType.CLICK_ELEMENT, "click", "click", target="")
        self.assertEqual(policy.evaluate(cmd).level, RiskLevel.AMBIGUOUS)


class TestScreenSelectionAndActions(unittest.TestCase):
    def setUp(self) -> None:
        self.search_el = UIElement("el_1", "search", "Search", BoundingBox(500, 50, 900, 90), "uia", is_editable=True)
        self.btn1 = UIElement("el_2", "button", "Submit", BoundingBox(100, 200, 200, 240), "uia")
        self.btn2 = UIElement("el_3", "button", "Cancel", BoundingBox(220, 200, 320, 240), "uia")
        self.vid1 = UIElement("el_4", "link", "Python Full Course for Beginners", BoundingBox(100, 300, 600, 340), "uia")
        self.vid2 = UIElement("el_5", "link", "Antigravity Complete Tutorial 2026", BoundingBox(100, 400, 600, 440), "uia")
        self.obs = _make_obs([self.search_el, self.btn1, self.btn2, self.vid1, self.vid2])

    def test_find_search_field_ranks_search_control_first(self) -> None:
        res = find_search_field(self.obs)
        self.assertIsNotNone(res.element)
        assert res.element is not None
        self.assertEqual(res.element.element_id, "el_1")

    def test_ordinal_selection_first_video_and_second_button(self) -> None:
        first_vid = select_element(self.obs, "first video")
        self.assertIsNotNone(first_vid.element)
        assert first_vid.element is not None
        self.assertEqual(first_vid.element.element_id, "el_4")

        second_btn = select_element(self.obs, "second button")
        self.assertIsNotNone(second_btn.element)
        assert second_btn.element is not None
        self.assertEqual(second_btn.element.element_id, "el_3")

    def test_ambiguous_target_detected(self) -> None:
        obs = _make_obs([
            UIElement("a", "button", "Open Settings Panel", BoundingBox(10, 10, 100, 40), "uia"),
            UIElement("b", "button", "Open Settings Window", BoundingBox(10, 50, 100, 80), "uia"),
        ])
        res = select_element(obs, "open settings")
        self.assertTrue(res.ambiguous)
        self.assertIsNone(res.element)
        self.assertEqual(len(res.candidates), 2)

    def test_type_text_observes_types_and_verifies(self) -> None:
        typed_el = UIElement(
            "el_1", "search", "Search", BoundingBox(500, 50, 900, 90), "uia",
            is_editable=True, value="Antigravity course",
        )
        observer = MagicMock()
        observer.observe.side_effect = [self.obs, _make_obs([typed_el])]
        click_fn = MagicMock()
        write_fn = MagicMock()
        hotkey_fn = MagicMock()

        controller = ScreenController(
            observer=observer,
            click_fn=click_fn,
            write_fn=write_fn,
            hotkey_fn=hotkey_fn,
            sleep_fn=lambda _: None,
        )
        reply, _, _ = controller.type_text("Antigravity course")
        self.assertEqual(reply.status, ResponseStatus.COMPLETED)
        click_fn.assert_called_once_with(700, 70)
        hotkey_fn.assert_called_once_with("ctrl", "a")
        write_fn.assert_called_once_with("Antigravity course")

    def test_type_text_reports_failure_when_no_field_visible(self) -> None:
        observer = MagicMock()
        observer.observe.return_value = _make_obs([self.btn1])
        controller = ScreenController(observer=observer, click_fn=MagicMock(), write_fn=MagicMock(), sleep_fn=lambda _: None)
        reply, _, _ = controller.type_text("hello world")
        self.assertEqual(reply.status, ResponseStatus.FAILED)

    def test_click_scroll_and_safe_press_key(self) -> None:
        observer = MagicMock()
        observer.observe.return_value = self.obs
        click_fn = MagicMock()
        scroll_fn = MagicMock()
        press_fn = MagicMock()
        controller = ScreenController(
            observer=observer,
            click_fn=click_fn,
            scroll_fn=scroll_fn,
            press_fn=press_fn,
            sleep_fn=lambda _: None,
        )
        reply, _, _ = controller.click_element("Submit")
        self.assertEqual(reply.status, ResponseStatus.COMPLETED)
        click_fn.assert_called_once_with(150, 220)

        self.assertEqual(controller.scroll("down").status, ResponseStatus.COMPLETED)
        scroll_fn.assert_called_once_with(-500)

        self.assertEqual(controller.press_key("enter").status, ResponseStatus.COMPLETED)
        self.assertEqual(controller.press_key("f12").status, ResponseStatus.UNSUPPORTED_CAPABILITY)


if __name__ == "__main__":
    unittest.main()
