"""Explicit typed catalog of tools exposed to the LLM reasoning layer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, str] = field(default_factory=dict)


TOOL_CATALOG: tuple[ToolSpec, ...] = (
    ToolSpec("open_app", "Open a configured desktop application (e.g. chrome, notepad, calculator, vs code).", {"target": "app name"}),
    ToolSpec("open_folder", "Open a known user folder (downloads, documents, desktop, pictures, music, videos, home).", {"target": "folder name"}),
    ToolSpec("open_website", "Open a known website (youtube, google, github) or full https URL.", {"target": "site name or URL"}),
    ToolSpec("web_search", "Search the web in the default browser.", {"target": "search query"}),
    ToolSpec("youtube_search", "Search YouTube in the default browser.", {"target": "search query"}),
    ToolSpec("observe_screen", "Inspect the active desktop window and list visible UI elements.", {}),
    ToolSpec("click_element", "Click a visible UI control or ordinal result (e.g. 'search', 'first video', 'second button').", {"target": "element label or ordinal"}),
    ToolSpec("type_text", "Type text into a visible input/search field or the currently focused field.", {"target": "text to type", "field": "optional field name"}),
    ToolSpec("scroll", "Scroll the active window up or down.", {"target": "'up' or 'down'"}),
    ToolSpec("press_key", "Press a safe navigation key (enter, space, escape, backspace, tab).", {"target": "key name"}),
    ToolSpec("go_back", "Navigate back in the active window or browser.", {}),
    ToolSpec("pause_media", "Toggle play/pause for the active video or media player.", {}),
    ToolSpec("get_time", "Report the current local time.", {}),
    ToolSpec("get_date", "Report today's local date.", {}),
    ToolSpec("cancel_task", "Cancel the currently running task.", {}),
    ToolSpec("stop_listening", "Stop the assistant and exit.", {}),
)

ALLOWED_TOOL_NAMES = {tool.name for tool in TOOL_CATALOG}


def format_tool_catalog_for_prompt() -> str:
    lines = []
    for spec in TOOL_CATALOG:
        params = ", ".join(f"{k}: {v}" for k, v in spec.parameters.items())
        lines.append(f"- {spec.name}({params}): {spec.description}")
    return "\n".join(lines)


def sanitize_tool_call(raw: dict[str, Any]) -> tuple[str, dict[str, str]] | None:
    """Validate an LLM-suggested tool call against the explicit allowlist."""
    name = str(raw.get("intent") or raw.get("tool") or "").strip().lower()
    if name not in ALLOWED_TOOL_NAMES:
        return None
    target_val = raw.get("target")
    target = "" if target_val is None else str(target_val).strip()
    if target.lower() in {"none", "null", "undefined"}:
        target = ""
    slots: dict[str, str] = {}
    raw_field = raw.get("field")
    if raw_field is not None and str(raw_field).strip().lower() not in {"", "none", "null", "undefined"}:
        slots["field"] = str(raw_field).strip()
    return name, {"target": target, **slots}
