"""Consistent structured representations of visible desktop UI elements."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class BoundingBox:
    """Screen-space rectangle in physical pixels."""

    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return max(0, self.right - self.left)

    @property
    def height(self) -> int:
        return max(0, self.bottom - self.top)

    @property
    def center(self) -> tuple[int, int]:
        return (self.left + self.width // 2, self.top + self.height // 2)

    @property
    def is_valid(self) -> bool:
        return self.width > 0 and self.height > 0


@dataclass(frozen=True)
class UIElement:
    """Unified element representation from UI Automation or OCR."""

    element_id: str
    element_type: str  # e.g., button, edit, search, link, menu, text, list_item
    text: str
    bbox: BoundingBox
    source: str  # "uia" or "ocr"
    confidence: float = 1.0
    window_title: str = ""
    window_hwnd: int = 0
    is_enabled: bool = True
    is_focused: bool = False
    is_editable: bool = False
    value: str = ""
    control_ref: Any = field(default=None, repr=False, compare=False)


@dataclass
class ScreenObservation:
    """Snapshot of the active window and detected elements (never persisted raw)."""

    window_title: str
    window_hwnd: int
    elements: list[UIElement] = field(default_factory=list)
    timestamp: float = field(default_factory=time.monotonic)
    screen_width: int = 0
    screen_height: int = 0
    dpi_scale: float = 1.0
    sources_used: tuple[str, ...] = ()
    notes: str = ""

    def is_stale(self, max_age_seconds: float = 10.0) -> bool:
        return (time.monotonic() - self.timestamp) > max_age_seconds

    def summarize(self, max_items: int = 20) -> str:
        """Compact, privacy-conscious summary for speech or LLM reasoning."""
        header = f"Active window: {self.window_title or 'Unknown'} ({len(self.elements)} elements)"
        if not self.elements:
            return header + (f". {self.notes}" if self.notes else ".")
        items = []
        for el in self.elements[:max_items]:
            label = (el.text or el.value or "").strip().replace("\n", " ")[:60]
            if not label:
                continue
            flags = []
            if el.is_focused:
                flags.append("focused")
            if el.is_editable:
                flags.append("editable")
            flag_str = f" [{', '.join(flags)}]" if flags else ""
            items.append(f"- {el.element_id} ({el.element_type}, {el.source}): \"{label}\"{flag_str}")
        if not items:
            return header
        return header + "\n" + "\n".join(items)

    def brief_speech_summary(self) -> str:
        """Short spoken description of what is visible on screen."""
        title = self.window_title.strip() or "your desktop"
        buttons = [e for e in self.elements if e.element_type in {"button", "link"} and e.text.strip()]
        inputs = [e for e in self.elements if e.is_editable or e.element_type in {"edit", "search", "combobox"}]
        parts = [f"You are looking at {title}."]
        if inputs:
            parts.append(f"I see {len(inputs)} input {'field' if len(inputs) == 1 else 'fields'}.")
        if buttons:
            sample = ", ".join(e.text.strip()[:25] for e in buttons[:3])
            parts.append(f"Visible controls include {sample}.")
        elif not inputs and not self.elements:
            parts.append("I couldn't inspect detailed controls in this window.")
        return " ".join(parts)
