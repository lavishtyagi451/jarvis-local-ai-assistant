"""Short-lived conversational and screen context for follow-up commands."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field

from jarvis.commands.models import ParsedCommand
from jarvis.screen.models import ScreenObservation, UIElement


@dataclass(frozen=True)
class TurnRecord:
    user_text: str
    assistant_reply: str
    intent: str
    target: str = ""
    timestamp: float = field(default_factory=time.monotonic)


@dataclass
class SessionContext:
    """Maintains short-term memory with automatic staleness expiration."""

    max_turns: int = 8
    screen_ttl_seconds: float = 15.0
    turns: deque[TurnRecord] = field(default_factory=lambda: deque(maxlen=8))
    last_observation: ScreenObservation | None = None
    last_element: UIElement | None = None
    last_command: ParsedCommand | None = None
    last_typed_text: str = ""
    last_search_query: str = ""
    active_window_title: str = ""
    pending_clarification: str = ""
    last_failure_reason: str = ""

    def record_turn(
        self,
        user_text: str,
        assistant_reply: str,
        command: ParsedCommand | None = None,
    ) -> None:
        intent = command.intent.value if command else "none"
        target = command.target if command else ""
        self.turns.append(TurnRecord(user_text=user_text, assistant_reply=assistant_reply, intent=intent, target=target))
        if command is not None and command.intent.value not in {"unknown", "cancel_task"}:
            self.last_command = command

    def update_screen(self, observation: ScreenObservation, element: UIElement | None = None) -> None:
        self.last_observation = observation
        self.active_window_title = observation.window_title
        if element is not None:
            self.last_element = element

    def get_fresh_screen(self) -> ScreenObservation | None:
        if self.last_observation is None:
            return None
        if self.last_observation.is_stale(self.screen_ttl_seconds):
            return None
        return self.last_observation

    def summarize_for_llm(self, max_turns: int = 4) -> str:
        lines: list[str] = []
        if self.active_window_title:
            lines.append(f"Active window: {self.active_window_title}")
        if self.last_typed_text:
            lines.append(f"Last typed text: {self.last_typed_text}")
        if self.last_search_query:
            lines.append(f"Last search query: {self.last_search_query}")
        if self.last_failure_reason:
            lines.append(f"Last issue: {self.last_failure_reason}")
        recent = list(self.turns)[-max_turns:]
        for turn in recent:
            lines.append(f"User: {turn.user_text} -> Jarvis: {turn.assistant_reply}")
        return "\n".join(lines)

    def clear(self) -> None:
        self.turns.clear()
        self.last_observation = None
        self.last_element = None
        self.last_command = None
        self.last_typed_text = ""
        self.last_search_query = ""
        self.pending_clarification = ""
        self.last_failure_reason = ""
