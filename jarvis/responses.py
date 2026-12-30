"""Structured response statuses and safe text sanitization (eliminates 'None' replies)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

_INVALID_LITERAL_STRINGS = {"", "none", "null", "undefined", "nan"}


class ResponseStatus(str, Enum):
    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    NEEDS_CLARIFICATION = "needs_clarification"
    NEEDS_CONFIRMATION = "needs_confirmation"
    UNSUPPORTED_CAPABILITY = "unsupported_capability"
    FAILED = "failed"
    CANCELLED = "cancelled"


def sanitize_reply(value: Any, fallback: str) -> str:
    """Convert any value to a clean spoken string, never exposing None/null/undefined."""
    if value is None:
        return fallback
    text = str(value).strip()
    if text.lower() in _INVALID_LITERAL_STRINGS:
        return fallback
    return text


@dataclass(frozen=True)
class AssistantReply:
    """Normalized outcome returned by every assistant command or task."""

    status: ResponseStatus
    message: str
    should_stop: bool = False
    options: list[str] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)

    @property
    def success(self) -> bool:
        return self.status == ResponseStatus.COMPLETED

    def __post_init__(self) -> None:
        safe = sanitize_reply(self.message, "I couldn't generate a response for that, sir.")
        object.__setattr__(self, "message", safe)
