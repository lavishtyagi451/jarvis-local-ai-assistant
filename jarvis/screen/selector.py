"""Target element selection with ambiguity detection and ordinal matching."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from jarvis.screen.models import ScreenObservation, UIElement

_ORDINALS = {
    "first": 1,
    "1st": 1,
    "second": 2,
    "2nd": 2,
    "third": 3,
    "3rd": 3,
    "fourth": 4,
    "4th": 4,
    "fifth": 5,
    "5th": 5,
}

_SEARCH_KEYWORDS = ("search", "find", "query", "look up", "ask", "type here")
_SKIP_LINK_TEXT = {
    "home",
    "shorts",
    "subscriptions",
    "library",
    "history",
    "skip navigation",
    "sign in",
    "youtube",
    "back",
    "menu",
    "settings",
    "create",
    "notifications",
}


@dataclass(frozen=True)
class SelectionResult:
    element: UIElement | None = None
    candidates: list[UIElement] = field(default_factory=list)
    ambiguous: bool = False
    reason: str = ""


def find_search_field(observation: ScreenObservation, preferred_name: str = "") -> SelectionResult:
    """Locate the best search/input field in the active window."""
    if preferred_name.strip():
        named = select_element(observation, preferred_name, prefer_editable=True)
        if named.element is not None or named.ambiguous:
            return named

    editable = [e for e in observation.elements if e.is_enabled and (e.is_editable or e.element_type in {"search", "edit", "combobox"})]
    if not editable:
        return SelectionResult(reason="No editable input or search field is visible in the active window.")

    def score(el: UIElement) -> float:
        s = 0.0
        lower = el.text.lower()
        if el.element_type == "search":
            s += 5.0
        if any(k in lower for k in _SEARCH_KEYWORDS):
            s += 4.0
        if el.is_focused:
            s += 2.5
        if el.element_type == "edit":
            s += 1.5
        # Prefer fields near the top (typical search bars) while avoiding address bar if labeled "search" exists.
        if "address" in lower and "search" not in lower:
            s -= 1.0
        if el.bbox.top < max(250, observation.screen_height * 0.35 if observation.screen_height else 250):
            s += 1.0
        return s

    ranked = sorted(editable, key=score, reverse=True)
    top = ranked[0]
    return SelectionResult(element=top, candidates=ranked[:3], reason="Selected highest-ranked input field.")


def _parse_ordinal_query(query: str) -> tuple[int, str] | None:
    lower = query.strip().lower()
    lower = re.sub(r"^(?:the|a)\s+", "", lower)
    match = re.match(r"^(first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th)\s+(.*)$", lower)
    if not match:
        return None
    idx = _ORDINALS[match.group(1)]
    kind = match.group(2).strip()
    return idx, kind


def select_element(
    observation: ScreenObservation,
    query: str,
    prefer_editable: bool = False,
) -> SelectionResult:
    """Select a UI element by ordinal ('first video', 'second button') or label."""
    q = query.strip().lower()
    if not q:
        return SelectionResult(reason="No target description provided.")

    if q in {"search", "search bar", "search box", "search field", "input", "text box"} and prefer_editable:
        return find_search_field(observation)

    ordinal = _parse_ordinal_query(q)
    if ordinal is not None:
        index, kind = ordinal
        if any(w in kind for w in ("video", "result", "link")):
            candidates = [
                e for e in observation.elements
                if e.is_enabled
                and e.element_type in {"link", "list_item", "text"}
                and len(e.text.strip()) >= 12
                and e.text.strip().lower() not in _SKIP_LINK_TEXT
            ]
            # Deduplicate repeated accessible text nodes while keeping top-to-bottom order.
            unique: list[UIElement] = []
            seen_text: set[str] = set()
            for el in sorted(candidates, key=lambda e: (e.bbox.top, e.bbox.left)):
                key = el.text.strip().lower()
                if key not in seen_text:
                    seen_text.add(key)
                    unique.append(el)
            if 1 <= index <= len(unique):
                return SelectionResult(element=unique[index - 1], candidates=unique[:5])
            return SelectionResult(reason=f"I couldn't find result number {index} on the screen.")

        if "button" in kind:
            buttons = [e for e in observation.elements if e.is_enabled and e.element_type == "button" and e.text.strip()]
            buttons.sort(key=lambda e: (e.bbox.top, e.bbox.left))
            if 1 <= index <= len(buttons):
                return SelectionResult(element=buttons[index - 1], candidates=buttons[:5])
            return SelectionResult(reason=f"I couldn't find button number {index} on the screen.")

        if any(w in kind for w in ("field", "box", "input")):
            fields = [e for e in observation.elements if e.is_enabled and (e.is_editable or e.element_type in {"edit", "search"})]
            fields.sort(key=lambda e: (e.bbox.top, e.bbox.left))
            if 1 <= index <= len(fields):
                return SelectionResult(element=fields[index - 1], candidates=fields[:5])
            return SelectionResult(reason=f"I couldn't find input field number {index} on the screen.")

    # Direct exact / substring matching.
    scored: list[tuple[float, UIElement]] = []
    for el in observation.elements:
        if not el.is_enabled:
            continue
        label = (el.text or "").strip().lower()
        if not label:
            continue
        s = 0.0
        if label == q:
            s = 10.0
        elif q in label:
            s = 6.0 + (len(q) / max(len(label), 1))
        elif label in q and len(label) >= 3:
            s = 3.0
        else:
            q_words = set(q.split())
            l_words = set(label.split())
            overlap = len(q_words & l_words)
            if overlap:
                s = 2.0 * (overlap / len(q_words))
        if s > 0:
            if prefer_editable and (el.is_editable or el.element_type in {"search", "edit"}):
                s += 3.0
            if not prefer_editable and el.element_type in {"button", "link", "menu", "tab"}:
                s += 1.5
            s *= el.confidence
            scored.append((s, el))

    if not scored:
        return SelectionResult(reason=f"I couldn't find '{query}' on the current screen.")

    scored.sort(key=lambda item: item[0], reverse=True)
    best_score, best_el = scored[0]
    close = [el for sc, el in scored if sc >= best_score - 0.5 and el.text.strip().lower() != best_el.text.strip().lower()]
    if close and best_score < 8.5:
        candidates = [best_el, *close[:3]]
        return SelectionResult(
            candidates=candidates,
            ambiguous=True,
            reason=f"Multiple controls match '{query}'.",
        )

    return SelectionResult(element=best_el, candidates=[el for _, el in scored[:3]])
