"""Lightweight local memory: learned aliases, user preferences, and capability tracking."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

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
        key = normalize_command(raw_text, wake_word)
        return self._aliases.get(key)

    def learn(self, phrase: str, canonical_command: str, wake_word: str = "jarvis") -> bool:
        key = normalize_command(phrase, wake_word)
        value = canonical_command.strip()
        if not key or not value:
            return False
        self._aliases[key] = value
        self.save()
        logger.info("Learned command alias: '%s' -> '%s'", key, value)
        return True

    def clear(self) -> None:
        self._aliases = {}
        self.save()

    def list_aliases(self) -> dict[str, str]:
        return dict(self._aliases)


class PreferenceStore:
    """Optional JSON store for non-sensitive user preferences."""

    def __init__(self, path: str | Path = "preferences.json") -> None:
        self.path = Path(path)
        self.data: dict[str, Any] = {
            "preferred_browser": "default",
            "verbosity": "concise",
        }
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self.data.update(raw)
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Could not load preferences from %s: %s", self.path, exc)

    def save(self) -> None:
        try:
            self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        except OSError as exc:
            logger.warning("Could not save preferences to %s: %s", self.path, exc)

    def inspect_summary(self) -> str:
        pairs = ", ".join(f"{k}={v}" for k, v in self.data.items())
        return f"Stored preferences: {pairs}." if pairs else "No preferences stored."

    def clear(self) -> None:
        self.data = {"preferred_browser": "default", "verbosity": "concise"}
        self.save()


class CapabilityStore:
    """Tracks non-sensitive failure categories, missing capabilities, and verified recovery hints."""

    def __init__(self, path: str | Path = "capabilities.json") -> None:
        self.path = Path(path)
        self.missing_counts: dict[str, int] = {}
        self.failure_counts: dict[str, int] = {}
        self.recovery_hints: dict[str, str] = {}
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self.missing_counts = dict(raw.get("missing_counts", {}))
                self.failure_counts = dict(raw.get("failure_counts", {}))
                self.recovery_hints = dict(raw.get("recovery_hints", {}))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Could not load capability store from %s: %s", self.path, exc)

    def save(self) -> None:
        payload = {
            "missing_counts": self.missing_counts,
            "failure_counts": self.failure_counts,
            "recovery_hints": self.recovery_hints,
        }
        try:
            self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except OSError as exc:
            logger.warning("Could not save capability store to %s: %s", self.path, exc)

    def record_missing(self, category: str) -> int:
        key = category.strip().lower()[:60]
        self.missing_counts[key] = self.missing_counts.get(key, 0) + 1
        self.save()
        return self.missing_counts[key]

    def record_failure(self, failure_category: str) -> None:
        key = failure_category.strip().lower()[:60]
        self.failure_counts[key] = self.failure_counts.get(key, 0) + 1
        self.save()

    def record_recovery(self, key: str, hint: str) -> None:
        self.recovery_hints[key.strip().lower()[:60]] = hint.strip()[:120]
        self.save()
