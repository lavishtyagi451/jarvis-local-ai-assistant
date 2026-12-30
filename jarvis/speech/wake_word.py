"""Wake-word detection using word-boundary keyword matching."""

from __future__ import annotations

import re


class KeywordWakeWordDetector:
    """Detects the configured wake word in a transcript."""

    def __init__(self, wake_word: str = "jarvis") -> None:
        self.wake_word = wake_word.strip().lower()
        if not self.wake_word:
            raise ValueError("wake_word must not be empty.")
        self._pattern = re.compile(rf"\b{re.escape(self.wake_word)}\b", re.IGNORECASE)

    def detect(self, transcript: str) -> bool:
        """Return True if the wake word appears as a standalone word in transcript."""
        if not transcript:
            return False
        return bool(self._pattern.search(transcript))

    def strip_wake_word(self, transcript: str) -> str:
        """Return any command spoken immediately after the wake word in the same utterance."""
        match = self._pattern.search(transcript)
        if not match:
            return ""
        remainder = transcript[match.end() :].strip(" ,.:;!?")
        return remainder
