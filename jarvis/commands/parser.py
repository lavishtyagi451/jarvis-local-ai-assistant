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
    "stop",
    "quit",
    "exit",
    "goodbye",
    "bye",
    "shut down",
    "shutdown",
    "sleep",
}

_HELP_PHRASES = {
    "help",
    "what can you do",
    "commands",
    "list commands",
}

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

        if normalized in _HELP_PHRASES:
            return ParsedCommand(IntentType.HELP, raw_text, normalized)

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
