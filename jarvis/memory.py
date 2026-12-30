"""Persistent learned command aliases for safe self-improvement."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from jarvis.commands.parser import normalize_command

logger = logging.getLogger("jarvis.memory")


class CommandMemory:
    """Stores user-taught phrase -> canonical command mappings on disk."""

    def __init__(self, path: str | Path = "learned_commands.json") -> None:
        self.path = Path(path)
        self._aliases: dict[str, str] = {}
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            self._aliases = {}
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self._aliases = {
                    str(k).strip().lower(): str(v).strip()
                    for k, v in data.items()
                    if str(k).strip() and str(v).strip()
                }
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Could not load learned commands from %s: %s", self.path, exc)
            self._aliases = {}

    def save(self) -> None:
        try:
            self.path.write_text(json.dumps(self._aliases, indent=2), encoding="utf-8")
        except OSError as exc:
            logger.warning("Could not save learned commands to %s: %s", self.path, exc)

    def resolve(self, raw_text: str, wake_word: str = "jarvis") -> str | None:
        """Return a learned canonical command for raw_text, or None."""
        key = normalize_command(raw_text, wake_word)
        return self._aliases.get(key)

    def learn(self, phrase: str, canonical_command: str, wake_word: str = "jarvis") -> bool:
        """Save a new phrase -> canonical command mapping."""
        key = normalize_command(phrase, wake_word)
        value = canonical_command.strip()
        if not key or not value:
            return False
        self._aliases[key] = value
        self.save()
        logger.info("Learned command alias: '%s' -> '%s'", key, value)
        return True

    def list_aliases(self) -> dict[str, str]:
        return dict(self._aliases)
