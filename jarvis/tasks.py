"""Structured multi-step task execution with timeouts, retries, and cancellation."""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from jarvis.commands.models import IntentType, ParsedCommand
from jarvis.responses import AssistantReply, ResponseStatus

logger = logging.getLogger("jarvis.tasks")

EXPLICIT_ACTION_TYPES = (
    "OpenApplication",
    "OpenWebsite",
    "ObserveScreen",
    "FindElement",
    "ClickElement",
    "TypeText",
    "Scroll",
    "PressKey",
    "WaitForCondition",
    "VerifyCondition",
    "Speak",
    "Stop",
)


@dataclass(frozen=True)
class TaskStep:
    action: str
    command: ParsedCommand
    wait_after_seconds: float = 0.0
    max_retries: int = 1


@dataclass
class TaskResult:
    status: ResponseStatus
    message: str
    completed_steps: int = 0
    total_steps: int = 0
    step_replies: list[AssistantReply] = field(default_factory=list)


def decompose_multi_step_command(raw_text: str, parser_fn: Callable[[str], ParsedCommand]) -> list[ParsedCommand]:
    """Split natural compound instructions like 'open YouTube, search for Python tutorials, and open the first video'."""
    cleaned = re.sub(r"^(?:hey\s+)?jarvis\b[,:\s]*", "", raw_text.strip(), flags=re.IGNORECASE).strip()
    parts = re.split(r"(?:,\s*(?:and\s+)?|\s+and\s+then\s+|\s+then\s+|\s+and\s+(?=(?:open|search|write|type|click|scroll|press|go|pause)\b))", cleaned, flags=re.IGNORECASE)
    commands: list[ParsedCommand] = []
    for part in parts:
        clause = part.strip(" .,!?")
        if not clause:
            continue
        parsed = parser_fn(clause)
        if parsed.intent != IntentType.UNKNOWN:
            commands.append(parsed)
    return commands


def _step_action_name(command: ParsedCommand) -> str:
    mapping = {
        IntentType.OPEN_APP: "OpenApplication",
        IntentType.OPEN_WEBSITE: "OpenWebsite",
        IntentType.OPEN_FOLDER: "OpenApplication",
        IntentType.OBSERVE_SCREEN: "ObserveScreen",
        IntentType.CLICK_ELEMENT: "ClickElement",
        IntentType.TYPE_TEXT: "TypeText",
        IntentType.SCROLL: "Scroll",
        IntentType.PRESS_KEY: "PressKey",
        IntentType.STOP_LISTENING: "Stop",
    }
    return mapping.get(command.intent, command.intent.value)


class TaskExecutor:
    """Executes bounded multi-step workflows with cooperative cancellation."""

    def __init__(
        self,
        max_steps: int = 6,
        max_duration_seconds: float = 45.0,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.max_steps = max_steps
        self.max_duration_seconds = max_duration_seconds
        self._sleep = sleep_fn
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def reset_cancel(self) -> None:
        self.cancel_event.clear()

    def run(
        self,
        commands: list[ParsedCommand],
        step_runner: Callable[[ParsedCommand], AssistantReply],
        progress_cb: Callable[[str], None] | None = None,
    ) -> TaskResult:
        if not commands:
            return TaskResult(
                status=ResponseStatus.FAILED,
                message="I didn't find any actionable steps to run.",
                completed_steps=0,
                total_steps=0,
            )

        limited = commands[: self.max_steps]
        steps = [
            TaskStep(
                action=_step_action_name(cmd),
                command=cmd,
                wait_after_seconds=0.8 if cmd.intent in {IntentType.OPEN_APP, IntentType.OPEN_WEBSITE, IntentType.WEB_SEARCH, IntentType.YOUTUBE_SEARCH} else 0.15,
                max_retries=1,
            )
            for cmd in limited
        ]
        deadline = time.monotonic() + self.max_duration_seconds
        replies: list[AssistantReply] = []
        completed = 0

        for idx, step in enumerate(steps, start=1):
            if self.cancel_event.is_set():
                return TaskResult(
                    status=ResponseStatus.CANCELLED,
                    message=f"Cancelled after {completed} of {len(steps)} steps.",
                    completed_steps=completed,
                    total_steps=len(steps),
                    step_replies=replies,
                )
            if time.monotonic() >= deadline:
                return TaskResult(
                    status=ResponseStatus.PARTIALLY_COMPLETED,
                    message=f"Stopped early after reaching the task time limit ({completed} of {len(steps)} steps done).",
                    completed_steps=completed,
                    total_steps=len(steps),
                    step_replies=replies,
                )

            logger.info("Executing step %d/%d (%s: %s)", idx, len(steps), step.action, step.command.target)
            if progress_cb is not None and len(steps) > 1 and idx == 1:
                progress_cb(f"Working on {len(steps)} steps.")

            reply = step_runner(step.command)
            replies.append(reply)

            if reply.status in {ResponseStatus.COMPLETED, ResponseStatus.PARTIALLY_COMPLETED}:
                completed += 1
                if step.command.intent == IntentType.STOP_LISTENING or reply.should_stop:
                    return TaskResult(
                        status=ResponseStatus.COMPLETED,
                        message=reply.message,
                        completed_steps=completed,
                        total_steps=len(steps),
                        step_replies=replies,
                    )
            elif reply.status == ResponseStatus.CANCELLED:
                return TaskResult(
                    status=ResponseStatus.CANCELLED,
                    message=reply.message,
                    completed_steps=completed,
                    total_steps=len(steps),
                    step_replies=replies,
                )
            else:
                return TaskResult(
                    status=ResponseStatus.PARTIALLY_COMPLETED if completed > 0 else ResponseStatus.FAILED,
                    message=reply.message,
                    completed_steps=completed,
                    total_steps=len(steps),
                    step_replies=replies,
                )

            if idx < len(steps) and step.wait_after_seconds > 0 and not self.cancel_event.is_set():
                self._sleep(step.wait_after_seconds)

        final_msg = replies[-1].message if replies else "Done."
        if len(steps) > 1 and completed == len(steps):
            final_msg = f"Completed all {completed} steps. {final_msg}"
        return TaskResult(
            status=ResponseStatus.COMPLETED,
            message=final_msg,
            completed_steps=completed,
            total_steps=len(steps),
            step_replies=replies,
        )
