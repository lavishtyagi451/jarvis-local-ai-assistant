"""Intent router dispatching ParsedCommand instances to action handlers."""

from __future__ import annotations

from jarvis.actions.desktop import DesktopActions
from jarvis.actions.web import WebActions
from jarvis.commands.models import ActionResult, IntentType, ParsedCommand

HELP_TEXT = (
    "I can open apps like Chrome, Notepad, Calculator, and VS Code, "
    "open folders like Downloads, open YouTube, search the web, "
    "search YouTube, tell you the time or date, or stop listening."
)


class ActionRouter:
    """Routes parsed intents to desktop and web action handlers."""

    def __init__(self, desktop: DesktopActions, web: WebActions) -> None:
        self.desktop = desktop
        self.web = web

    def route(self, command: ParsedCommand) -> ActionResult:
        intent = command.intent

        if intent == IntentType.OPEN_APP:
            return self.desktop.open_app(command.target)
        if intent == IntentType.OPEN_FOLDER:
            return self.desktop.open_folder(command.target)
        if intent == IntentType.OPEN_WEBSITE:
            return self.web.open_website(command.target)
        if intent == IntentType.WEB_SEARCH:
            return self.web.web_search(command.target)
        if intent == IntentType.YOUTUBE_SEARCH:
            return self.web.youtube_search(command.target)
        if intent == IntentType.GET_TIME:
            return self.desktop.get_time()
        if intent == IntentType.GET_DATE:
            return self.desktop.get_date()
        if intent == IntentType.HELP:
            return ActionResult(success=True, message=HELP_TEXT)
        if intent == IntentType.STOP_LISTENING:
            return ActionResult(success=True, message="Stopping now. Goodbye.", should_stop=True)

        return ActionResult(
            success=False,
            message="Sorry, I didn't understand that command. Say 'help' to hear what I can do.",
        )
