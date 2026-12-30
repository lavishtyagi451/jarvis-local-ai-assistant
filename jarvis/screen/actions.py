"""Verified Perception-Action-Verification desktop actions."""

from __future__ import annotations

import logging
import time
from typing import Callable

from jarvis.responses import AssistantReply, ResponseStatus
from jarvis.screen.models import ScreenObservation, UIElement
from jarvis.screen.observer import ScreenObserver
from jarvis.screen.selector import find_search_field, select_element

logger = logging.getLogger("jarvis.screen.actions")

_SAFE_KEYS = {
    "enter": "enter",
    "return": "enter",
    "space": "space",
    "escape": "esc",
    "esc": "esc",
    "tab": "tab",
    "backspace": "backspace",
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
}


class ScreenController:
    """Executes safe UI actions using Observe -> Understand -> Select -> Execute -> Re-observe -> Verify."""

    def __init__(
        self,
        observer: ScreenObserver,
        click_fn: Callable[[int, int], None] | None = None,
        write_fn: Callable[[str], None] | None = None,
        press_fn: Callable[[str], None] | None = None,
        hotkey_fn: Callable[..., None] | None = None,
        scroll_fn: Callable[[int], None] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        max_retries: int = 2,
    ) -> None:
        self.observer = observer
        self._click_fn = click_fn
        self._write_fn = write_fn
        self._press_fn = press_fn
        self._hotkey_fn = hotkey_fn
        self._scroll_fn = scroll_fn
        self._sleep = sleep_fn
        self.max_retries = max_retries

    def _pyautogui(self):  # type: ignore[no-untyped-def]
        import pyautogui

        pyautogui.FAILSAFE = True
        return pyautogui

    def _click_at(self, x: int, y: int) -> None:
        if self._click_fn is not None:
            self._click_fn(x, y)
            return
        self._pyautogui().click(x, y)

    def _write(self, text: str) -> None:
        if self._write_fn is not None:
            self._write_fn(text)
            return
        self._pyautogui().write(text, interval=0.015)

    def _press(self, key: str) -> None:
        if self._press_fn is not None:
            self._press_fn(key)
            return
        self._pyautogui().press(key)

    def _hotkey(self, *keys: str) -> None:
        if self._hotkey_fn is not None:
            self._hotkey_fn(*keys)
            return
        self._pyautogui().hotkey(*keys)

    def _scroll(self, amount: int) -> None:
        if self._scroll_fn is not None:
            self._scroll_fn(amount)
            return
        self._pyautogui().scroll(amount)

    def observe_screen(self, use_ocr_fallback: bool = True) -> tuple[ScreenObservation, AssistantReply]:
        obs = self.observer.observe(use_ocr_fallback=use_ocr_fallback)
        reply = AssistantReply(
            status=ResponseStatus.COMPLETED,
            message=obs.brief_speech_summary(),
            data={"window_title": obs.window_title, "element_count": len(obs.elements)},
        )
        return obs, reply

    def _verify_text_entered(self, target_text: str, before_hwnd: int) -> tuple[bool, ScreenObservation, str]:
        after = self.observer.observe(use_ocr_fallback=False)
        if before_hwnd and after.window_hwnd and after.window_hwnd != before_hwnd:
            return False, after, "The active window changed while typing."
        expected = target_text.strip().lower()
        for el in after.elements:
            if el.is_editable or el.element_type in {"search", "edit", "combobox"}:
                if expected and expected in (el.value or "").lower():
                    return True, after, "Verified text in field."
        # Some browser/Electron fields do not expose ValuePattern reliably.
        return False, after, "Text was typed, though I couldn't confirm it via accessibility."

    def type_text(self, text: str, field_name: str = "") -> tuple[AssistantReply, ScreenObservation | None, UIElement | None]:
        if not text.strip():
            return AssistantReply(ResponseStatus.NEEDS_CLARIFICATION, "What would you like me to type?"), None, None

        last_obs: ScreenObservation | None = None
        last_el: UIElement | None = None

        for attempt in range(self.max_retries):
            obs = self.observer.observe(use_ocr_fallback=False)
            last_obs = obs
            selection = find_search_field(obs, preferred_name=field_name)
            if selection.ambiguous:
                names = ", ".join(f"'{c.text}'" for c in selection.candidates[:3])
                return (
                    AssistantReply(
                        ResponseStatus.NEEDS_CLARIFICATION,
                        f"I found multiple matching fields: {names}. Which one should I use?",
                        options=[c.text for c in selection.candidates[:3]],
                    ),
                    obs,
                    None,
                )
            if selection.element is None:
                if attempt + 1 < self.max_retries:
                    self._sleep(0.3)
                    continue
                return (
                    AssistantReply(
                        ResponseStatus.FAILED,
                        "I can't find a search or input field on this screen right now.",
                        data={"failure": "element_not_found"},
                    ),
                    obs,
                    None,
                )

            el = selection.element
            last_el = el
            try:
                cx, cy = el.bbox.center
                self._click_at(cx, cy)
                self._sleep(0.08)
                self._hotkey("ctrl", "a")
                self._write(text)
            except Exception as exc:
                logger.warning("Failed typing attempt %d: %s", attempt + 1, exc)
                if attempt + 1 < self.max_retries:
                    self._sleep(0.25)
                    continue
                return (
                    AssistantReply(
                        ResponseStatus.FAILED,
                        f"I couldn't type into that field ({exc}).",
                        data={"failure": "action_error"},
                    ),
                    obs,
                    el,
                )

            self._sleep(0.15)
            verified, after_obs, note = self._verify_text_entered(text, before_hwnd=obs.window_hwnd)
            if verified:
                return AssistantReply(ResponseStatus.COMPLETED, "Entered."), after_obs, el
            if "changed" in note.lower() and attempt + 1 < self.max_retries:
                continue
            return (
                AssistantReply(
                    ResponseStatus.PARTIALLY_COMPLETED,
                    f"I typed '{text}' into the field, though I couldn't read it back to double-check.",
                    data={"verification": "unverified", "note": note},
                ),
                after_obs,
                el,
            )

        return (
            AssistantReply(ResponseStatus.FAILED, "I couldn't enter the text after retrying."),
            last_obs,
            last_el,
        )

    def click_element(self, query: str) -> tuple[AssistantReply, ScreenObservation | None, UIElement | None]:
        if not query.strip():
            return AssistantReply(ResponseStatus.NEEDS_CLARIFICATION, "What should I click?"), None, None

        last_obs: ScreenObservation | None = None
        for attempt in range(self.max_retries):
            obs = self.observer.observe(use_ocr_fallback=True)
            last_obs = obs
            selection = select_element(obs, query, prefer_editable=False)
            if selection.ambiguous:
                names = ", ".join(f"'{c.text}'" for c in selection.candidates[:3])
                return (
                    AssistantReply(
                        ResponseStatus.NEEDS_CLARIFICATION,
                        f"I see multiple matches for '{query}': {names}. Which one should I click?",
                        options=[c.text for c in selection.candidates[:3]],
                    ),
                    obs,
                    None,
                )
            if selection.element is None:
                if attempt + 1 < self.max_retries:
                    self._sleep(0.3)
                    continue
                return (
                    AssistantReply(
                        ResponseStatus.FAILED,
                        selection.reason or f"I couldn't find '{query}' on the screen.",
                        data={"failure": "element_not_found"},
                    ),
                    obs,
                    None,
                )

            el = selection.element
            cx, cy = el.bbox.center
            try:
                self._click_at(cx, cy)
            except Exception as exc:
                logger.warning("Click failed on attempt %d: %s", attempt + 1, exc)
                if attempt + 1 < self.max_retries:
                    continue
                return (
                    AssistantReply(ResponseStatus.FAILED, f"I couldn't click '{el.text}'."),
                    obs,
                    el,
                )

            self._sleep(0.2)
            after = self.observer.observe(use_ocr_fallback=False)
            label = el.text.strip()[:40] or query
            return (
                AssistantReply(
                    ResponseStatus.COMPLETED,
                    f"Clicked {label}.",
                    data={"window_changed": after.window_hwnd != obs.window_hwnd},
                ),
                after,
                el,
            )

        return AssistantReply(ResponseStatus.FAILED, f"I couldn't click '{query}'."), last_obs, None

    def scroll(self, direction: str) -> AssistantReply:
        lower = direction.strip().lower()
        amount = -500 if "down" in lower else 500
        try:
            self._scroll(amount)
            label = "down" if amount < 0 else "up"
            return AssistantReply(ResponseStatus.COMPLETED, f"Scrolled {label}.")
        except Exception as exc:
            logger.warning("Scroll failed: %s", exc)
            return AssistantReply(ResponseStatus.FAILED, "I couldn't scroll the active window.")

    def press_key(self, key_name: str) -> AssistantReply:
        key = _SAFE_KEYS.get(key_name.strip().lower())
        if not key:
            return AssistantReply(
                ResponseStatus.UNSUPPORTED_CAPABILITY,
                f"I don't allow pressing the key '{key_name}' for safety.",
            )
        try:
            self._press(key)
            return AssistantReply(ResponseStatus.COMPLETED, f"Pressed {key}.")
        except Exception as exc:
            logger.warning("Key press failed: %s", exc)
            return AssistantReply(ResponseStatus.FAILED, f"I couldn't press {key}.")

    def go_back(self) -> AssistantReply:
        try:
            self._hotkey("alt", "left")
            return AssistantReply(ResponseStatus.COMPLETED, "Going back.")
        except Exception as exc:
            logger.warning("Go back failed: %s", exc)
            return AssistantReply(ResponseStatus.FAILED, "I couldn't go back.")

    def pause_media(self) -> AssistantReply:
        try:
            self._press("playpause")
            return AssistantReply(ResponseStatus.COMPLETED, "Toggled playback.")
        except Exception:
            try:
                self._press("space")
                return AssistantReply(ResponseStatus.COMPLETED, "Toggled playback.")
            except Exception as exc:
                logger.warning("Pause media failed: %s", exc)
                return AssistantReply(ResponseStatus.FAILED, "I couldn't pause the video.")
