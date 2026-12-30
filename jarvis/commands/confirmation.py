"""Confirmation policy separating routine, ambiguous, and consequential actions."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from jarvis.commands.models import IntentType, ParsedCommand


class RiskLevel(str, Enum):
    ROUTINE = "routine"
    AMBIGUOUS = "ambiguous"
    CONSEQUENTIAL = "consequential"


@dataclass(frozen=True)
class ConfirmationDecision:
    level: RiskLevel
    reason: str = ""
    prompt: str = ""

    @property
    def needs_confirmation(self) -> bool:
        return self.level == RiskLevel.CONSEQUENTIAL

    @property
    def needs_clarification(self) -> bool:
        return self.level == RiskLevel.AMBIGUOUS


_CONSEQUENTIAL_PATTERNS = (
    re.compile(r"\b(?:permanently\s+delete|delete\s+file|delete\s+all|format\s+drive|rm\s+-rf|empty\s+recycle)\b"),
    re.compile(r"\b(?:send\s+(?:this\s+|the\s+)?(?:email|message|text|dm|whatsapp)|reply\s+to\s+all)\b"),
    re.compile(r"\b(?:buy|purchase|checkout|place\s+order|pay\s+now|transfer\s+money|wire\s+money)\b"),
    re.compile(r"\b(?:submit\s+(?:the\s+)?(?:form|application|payment|order)|confirm\s+order|post\s+publicly)\b"),
)

_ROUTINE_INTENTS = {
    IntentType.OPEN_APP,
    IntentType.OPEN_FOLDER,
    IntentType.OPEN_WEBSITE,
    IntentType.WEB_SEARCH,
    IntentType.YOUTUBE_SEARCH,
    IntentType.GET_TIME,
    IntentType.GET_DATE,
    IntentType.STOP_LISTENING,
    IntentType.HELP,
    IntentType.OBSERVE_SCREEN,
    IntentType.CLICK_ELEMENT,
    IntentType.TYPE_TEXT,
    IntentType.SCROLL,
    IntentType.PRESS_KEY,
    IntentType.GO_BACK,
    IntentType.PAUSE_MEDIA,
    IntentType.CANCEL_TASK,
    IntentType.MULTI_STEP,
}


class ConfirmationPolicy:
    """Evaluates whether a parsed command runs immediately, clarifies, or confirms."""

    def __init__(self, confirm_consequential: bool = True, confirm_all: bool = False) -> None:
        self.confirm_consequential = confirm_consequential
        self.confirm_all = confirm_all

    def evaluate(self, command: ParsedCommand) -> ConfirmationDecision:
        text = command.normalized_text or command.raw_text.lower()

        if self.confirm_consequential:
            for pattern in _CONSEQUENTIAL_PATTERNS:
                if pattern.search(text):
                    return ConfirmationDecision(
                        level=RiskLevel.CONSEQUENTIAL,
                        reason="Action may send messages, modify/delete data, spend money, or submit a form.",
                        prompt=f"This action looks important: '{command.raw_text.strip()}'. Should I go ahead?",
                    )

        if command.intent in {
            IntentType.OPEN_APP,
            IntentType.OPEN_FOLDER,
            IntentType.OPEN_WEBSITE,
            IntentType.WEB_SEARCH,
            IntentType.YOUTUBE_SEARCH,
            IntentType.TYPE_TEXT,
            IntentType.CLICK_ELEMENT,
        } and not command.target.strip():
            return ConfirmationDecision(
                level=RiskLevel.AMBIGUOUS,
                reason="Missing target.",
                prompt="Which target should I use for that command?",
            )

        if self.confirm_all and command.intent in {
            IntentType.OPEN_APP,
            IntentType.OPEN_FOLDER,
            IntentType.OPEN_WEBSITE,
            IntentType.WEB_SEARCH,
            IntentType.YOUTUBE_SEARCH,
        }:
            return ConfirmationDecision(
                level=RiskLevel.CONSEQUENTIAL,
                reason="User configured confirm_all=true.",
                prompt="Should I do that command?",
            )

        if command.intent in _ROUTINE_INTENTS:
            return ConfirmationDecision(level=RiskLevel.ROUTINE)

        return ConfirmationDecision(
            level=RiskLevel.AMBIGUOUS,
            reason="Unrecognized intent.",
            prompt="Could you rephrase that command?",
        )
