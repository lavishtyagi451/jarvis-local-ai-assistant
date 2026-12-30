"""Desktop application, folder, and system clock actions."""

from __future__ import annotations

import logging
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Callable

from jarvis.actions.app_registry import AppRegistry
from jarvis.commands.models import ActionResult

logger = logging.getLogger("jarvis.actions.desktop")

FOLDER_ALIASES: dict[str, str] = {
    "downloads": "Downloads",
    "download": "Downloads",
    "documents": "Documents",
    "document": "Documents",
    "desktop": "Desktop",
    "pictures": "Pictures",
    "photos": "Pictures",
    "music": "Music",
    "videos": "Videos",
    "home": "",
}


class DesktopActions:
    """Performs safe local desktop tasks without shell=True."""

    def __init__(
        self,
        app_registry: AppRegistry,
        popen_fn: Callable[..., object] = subprocess.Popen,
        now_fn: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.app_registry = app_registry
        self._popen = popen_fn
        self._now = now_fn

    def open_app(self, app_name: str) -> ActionResult:
        command = self.app_registry.lookup(app_name)
        if command is None:
            return ActionResult(
                success=False,
                message=f"I don't know how to open '{app_name}'. You can add it to config.json.",
            )

        resolved = self.app_registry.resolve_executable(command)
        if resolved is None:
            return ActionResult(
                success=False,
                message=f"I couldn't find '{app_name}' installed on this computer.",
            )

        try:
            self._popen(resolved, shell=False)
            logger.info("Launched app '%s' with command %s", app_name, resolved)
            return ActionResult(success=True, message=f"Opening {app_name}.")
        except OSError as exc:
            logger.error("Failed to launch app '%s': %s", app_name, exc)
            return ActionResult(success=False, message=f"Sorry, I failed to open {app_name}.")

    def open_folder(self, folder_name: str) -> ActionResult:
        key = folder_name.strip().lower()
        relative = FOLDER_ALIASES.get(key)
        if relative is None:
            return ActionResult(
                success=False,
                message=f"I don't recognize the folder '{folder_name}'.",
            )

        target_path = Path.home() / relative if relative else Path.home()
        if not target_path.exists():
            return ActionResult(
                success=False,
                message=f"The {folder_name} folder does not exist at {target_path}.",
            )

        try:
            self._popen(["explorer.exe", str(target_path)], shell=False)
            logger.info("Opened folder '%s'", target_path)
            return ActionResult(success=True, message=f"Opening your {relative or 'home'} folder.")
        except OSError as exc:
            logger.error("Failed to open folder '%s': %s", target_path, exc)
            return ActionResult(success=False, message=f"Sorry, I couldn't open your {folder_name} folder.")

    def get_time(self) -> ActionResult:
        now = self._now()
        formatted = now.strftime("%I:%M %p").lstrip("0")
        return ActionResult(success=True, message=f"It is {formatted}.")

    def get_date(self) -> ActionResult:
        now = self._now()
        formatted = now.strftime("%A, %B %d, %Y").replace(" 0", " ")
        return ActionResult(success=True, message=f"Today is {formatted}.")
