"""Maintainable registry mapping friendly app names to safe command lists."""

from __future__ import annotations

import shutil
from pathlib import Path


class AppRegistry:
    """Stores explicit application mappings and resolves executable paths safely."""

    def __init__(self, apps: dict[str, list[str]]) -> None:
        self._apps: dict[str, list[str]] = {
            name.strip().lower(): list(cmd) for name, cmd in apps.items()
        }

    def lookup(self, name: str) -> list[str] | None:
        """Return the configured command list for an app name, or None."""
        key = name.strip().lower()
        return list(self._apps[key]) if key in self._apps else None

    def resolve_executable(self, command: list[str]) -> list[str] | None:
        """Resolve an executable path if it exists on PATH or as a direct file."""
        if not command:
            return None
        exe = command[0]
        exe_path = Path(exe)
        if exe_path.is_file():
            return [str(exe_path), *command[1:]]
        found = shutil.which(exe)
        if found:
            return [found, *command[1:]]
        return None

    def list_apps(self) -> list[str]:
        """Return sorted list of registered app names."""
        return sorted(self._apps.keys())
