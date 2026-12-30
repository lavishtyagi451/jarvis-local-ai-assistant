"""Data models for parsed intents and action results."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class IntentType(str, Enum):
    OPEN_APP = "open_app"
    OPEN_FOLDER = "open_folder"
    OPEN_WEBSITE = "open_website"
    WEB_SEARCH = "web_search"
    YOUTUBE_SEARCH = "youtube_search"
    GET_TIME = "get_time"
    GET_DATE = "get_date"
    STOP_LISTENING = "stop_listening"
    CANCEL_TASK = "cancel_task"
    HELP = "help"
    # Screen-aware intents
    OBSERVE_SCREEN = "observe_screen"
    CLICK_ELEMENT = "click_element"
    TYPE_TEXT = "type_text"
    SCROLL = "scroll"
    PRESS_KEY = "press_key"
    GO_BACK = "go_back"
    PAUSE_MEDIA = "pause_media"
    # Multi-step / meta
    MULTI_STEP = "multi_step"
    CAPABILITY_CHECK = "capability_check"
    MEMORY_INSPECT = "memory_inspect"
    MEMORY_CLEAR = "memory_clear"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ParsedCommand:
    """Normalized command representation produced by the parser."""

    intent: IntentType
    raw_text: str
    normalized_text: str
    target: str = ""
    slots: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ActionResult:
    """Structured outcome returned by an action handler."""

    success: bool
    message: str
    should_stop: bool = False
