"""Command normalization and rule-based intent parser."""

from __future__ import annotations

import re

from jarvis.commands.models import IntentType, ParsedCommand

_POLITE_PREFIXES = (
    "please ",
    "could you ",
    "can you ",
    "would you ",
    "hey ",
)

_STOP_PHRASES = {
    "stop listening",
    "quit",
    "exit",
    "goodbye",
    "bye",
    "shut down",
    "shutdown",
}

_CANCEL_PHRASES = {
    "stop",
    "cancel",
    "cancel task",
    "abort",
    "never mind",
    "nevermind",
}

_HELP_PHRASES = {
    "help",
    "what can you do",
    "commands",
    "list commands",
}

_OBSERVE_PHRASES = {
    "what is on my screen",
    "what's on my screen",
    "describe my screen",
    "read my screen",
    "look at my screen",
    "observe screen",
    "check screen",
    "what do you see",
}

_GO_BACK_PHRASES = {"go back", "back", "previous page"}
_PAUSE_MEDIA_PHRASES = {"pause", "pause the video", "pause video", "play pause", "resume", "resume video", "resume the video"}
_SUBMIT_SEARCH_PHRASES = {"search it", "submit search", "submit it", "press enter", "hit enter"}

_TIME_PATTERNS = (
    r"\bwhat(?:'s| is) the time\b",
    r"\bwhat time is it\b",
    r"\btell me the time\b",
    r"^time$",
)

_DATE_PATTERNS = (
    r"\bwhat(?:'s| is) today(?:'s|s)? date\b",
    r"\bwhat(?:'s| is) the date\b",
    r"\bwhat day is it\b",
    r"\btell me the date\b",
    r"^date$",
)

_KNOWN_FOLDERS = {
    "downloads",
    "download",
    "documents",
    "document",
    "desktop",
    "pictures",
    "photos",
    "music",
    "videos",
    "home",
}


def normalize_command(text: str, wake_word: str = "jarvis") -> str:
    """Clean, lowercase, strip punctuation, and remove leading wake word."""
    cleaned = text.strip().lower()
    cleaned = re.sub(r"[?!.,;:]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    wake = wake_word.strip().lower()
    if wake:
        cleaned = re.sub(rf"^(?:hey\s+)?{re.escape(wake)}\b[,:\s]*", "", cleaned).strip()

    for prefix in _POLITE_PREFIXES:
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :].strip()

    return cleaned


def _strip_my_and_folder(target: str) -> str:
    cleaned = re.sub(r"^(?:my|the)\s+", "", target).strip()
    cleaned = re.sub(r"\s+folder$", "", cleaned).strip()
    return cleaned


class CommandParser:
    """Converts raw natural language text into a ParsedCommand."""

    def __init__(self, wake_word: str = "jarvis", known_websites: set[str] | None = None) -> None:
        self.wake_word = wake_word.strip().lower()
        self.known_websites = {w.lower() for w in (known_websites or {"youtube", "google", "github"})}

    def parse(self, raw_text: str) -> ParsedCommand:
        normalized = normalize_command(raw_text, self.wake_word)
        if not normalized:
            return ParsedCommand(IntentType.UNKNOWN, raw_text, normalized)

        if normalized in _STOP_PHRASES:
            return ParsedCommand(IntentType.STOP_LISTENING, raw_text, normalized)

        if normalized in _CANCEL_PHRASES:
            return ParsedCommand(IntentType.CANCEL_TASK, raw_text, normalized)

        if normalized in _HELP_PHRASES:
            return ParsedCommand(IntentType.HELP, raw_text, normalized)

        if normalized in _OBSERVE_PHRASES:
            return ParsedCommand(IntentType.OBSERVE_SCREEN, raw_text, normalized)

        if normalized in _GO_BACK_PHRASES:
            return ParsedCommand(IntentType.GO_BACK, raw_text, normalized)

        if normalized in _PAUSE_MEDIA_PHRASES:
            return ParsedCommand(IntentType.PAUSE_MEDIA, raw_text, normalized)

        if normalized in _SUBMIT_SEARCH_PHRASES:
            return ParsedCommand(IntentType.PRESS_KEY, raw_text, normalized, target="enter")

        if normalized in {"show preferences", "my preferences", "inspect memory", "show memory"}:
            return ParsedCommand(IntentType.MEMORY_INSPECT, raw_text, normalized)

        if normalized in {"clear preferences", "clear memory", "forget everything", "reset memory"}:
            return ParsedCommand(IntentType.MEMORY_CLEAR, raw_text, normalized)

        # Scroll intents
        if re.match(r"^scroll\s+down(?:\s+more|\s+a\s+bit)?$", normalized):
            return ParsedCommand(IntentType.SCROLL, raw_text, normalized, target="down")
        if re.match(r"^scroll\s+up(?:\s+more|\s+a\s+bit)?$", normalized):
            return ParsedCommand(IntentType.SCROLL, raw_text, normalized, target="up")

        # Key press intent
        press_match = re.match(r"^(?:press|hit)\s+(enter|return|space|escape|esc|tab|backspace|up|down|left|right)$", normalized)
        if press_match:
            return ParsedCommand(IntentType.PRESS_KEY, raw_text, normalized, target=press_match.group(1))

        # Type / write into a specific field: "type Python tutorials into the search bar"
        type_into = re.match(r"^(?:type|write|enter)\s+(.+?)\s+(?:into|in)\s+(?:the\s+)?(.+)$", normalized)
        if type_into:
            text_val = type_into.group(1).strip()
            field_val = type_into.group(2).strip()
            return ParsedCommand(IntentType.TYPE_TEXT, raw_text, normalized, target=text_val, slots={"field": field_val})

        # Type / write into best visible search/input field: "write Antigravity course"
        type_simple = re.match(r"^(?:type|write)\s+(.+)$", normalized)
        if type_simple:
            return ParsedCommand(IntentType.TYPE_TEXT, raw_text, normalized, target=type_simple.group(1).strip())

        # Click / open ordinal result on screen: "open the first video", "click the second button", "click search"
        ordinal_open = re.match(
            r"^(?:open|click|select|tap)\s+(?:the\s+)?((?:first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th)\s+(?:video|result|link|button|field|box|input|one))$",
            normalized,
        )
        if ordinal_open:
            return ParsedCommand(IntentType.CLICK_ELEMENT, raw_text, normalized, target=ordinal_open.group(1).strip())

        click_match = re.match(r"^(?:click|tap|press)\s+(?:on\s+)?(?:the\s+)?(.+)$", normalized)
        if click_match:
            return ParsedCommand(IntentType.CLICK_ELEMENT, raw_text, normalized, target=click_match.group(1).strip())

        # Multi-step check (comma/then-separated action sequences like "open YouTube, search for X, and open the first video")
        if ("," in raw_text or " and then " in normalized or " then " in normalized) and len(normalized.split()) >= 5:
            clauses = re.split(
                r"(?:,\s*(?:and\s+)?|\s+and\s+then\s+|\s+then\s+)",
                normalized,
            )
            valid_clauses = [c.strip() for c in clauses if c.strip()]
            if len(valid_clauses) >= 2:
                # Only treat as MULTI_STEP if this isn't simply "open youtube and search for ..."
                if not re.match(r"^(?:open|go\s+to)\s+youtube\s+and\s+(?:search|play|look\s+up)\b", normalized):
                    return ParsedCommand(IntentType.MULTI_STEP, raw_text, normalized, target=normalized)

        for pattern in _TIME_PATTERNS:
            if re.search(pattern, normalized):
                return ParsedCommand(IntentType.GET_TIME, raw_text, normalized)

        for pattern in _DATE_PATTERNS:
            if re.search(pattern, normalized):
                return ParsedCommand(IntentType.GET_DATE, raw_text, normalized)

        # YouTube playback/search intent (including compound "open youtube and search for ...")
        yt_compound = re.match(
            r"^(?:open|go\s+to)\s+youtube\s+and\s+(?:search\s+(?:for\s+)?|play\s+|look\s+up\s+)(.+)$",
            normalized,
        )
        if yt_compound:
            query = yt_compound.group(1).strip()
            return ParsedCommand(IntentType.YOUTUBE_SEARCH, raw_text, normalized, target=query)

        yt_play = re.match(r"^play\s+(.+?)\s+on\s+youtube$", normalized)
        if yt_play:
            query = yt_play.group(1).strip()
            return ParsedCommand(IntentType.YOUTUBE_SEARCH, raw_text, normalized, target=query)

        yt_search = re.match(
            r"^(?:search\s+youtube\s+for|youtube\s+search\s+for|search\s+on\s+youtube\s+for|search\s+youtube|youtube\s+search)\s+(.+)$",
            normalized,
        )
        if yt_search:
            query = yt_search.group(1).strip()
            return ParsedCommand(IntentType.YOUTUBE_SEARCH, raw_text, normalized, target=query)

        # Web search intent
        web_search = re.match(r"^(?:search\s+for|search|google|look\s+up)\s+(.+)$", normalized)
        if web_search:
            query = web_search.group(1).strip()
            return ParsedCommand(IntentType.WEB_SEARCH, raw_text, normalized, target=query)

        # Open / launch / go to intent
        open_match = re.match(r"^(?:open|launch|start|go\s+to)\s+(.+)$", normalized)
        if open_match:
            raw_target = open_match.group(1).strip()
            folder_candidate = _strip_my_and_folder(raw_target)
            if "folder" in raw_target or folder_candidate in _KNOWN_FOLDERS:
                return ParsedCommand(IntentType.OPEN_FOLDER, raw_text, normalized, target=folder_candidate)
            if raw_target in self.known_websites or raw_target.startswith(("http://", "https://")):
                return ParsedCommand(IntentType.OPEN_WEBSITE, raw_text, normalized, target=raw_target)
            return ParsedCommand(IntentType.OPEN_APP, raw_text, normalized, target=raw_target)

        return ParsedCommand(IntentType.UNKNOWN, raw_text, normalized, target=normalized)
