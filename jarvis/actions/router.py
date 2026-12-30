"""Intent router dispatching ParsedCommand instances to desktop, web, and screen handlers."""

from __future__ import annotations

from jarvis.actions.desktop import DesktopActions
from jarvis.actions.web import WebActions
from jarvis.commands.models import ActionResult, IntentType, ParsedCommand
from jarvis.responses import AssistantReply, ResponseStatus
from jarvis.screen.actions import ScreenController
from jarvis.screen.models import ScreenObservation, UIElement

HELP_TEXT = (
    "I can open apps like Chrome, Notepad, Calculator, and VS Code, open folders like Downloads, "
    "search Google or YouTube, look at your screen, type into search fields, click buttons or results, "
    "scroll up or down, tell you the time or date, run multi-step workflows, and answer questions."
)


class ActionRouter:
    """Routes parsed intents to desktop, web, and screen-aware action handlers."""

    def __init__(
        self,
        desktop: DesktopActions,
        web: WebActions,
        screen: ScreenController | None = None,
    ) -> None:
        self.desktop = desktop
        self.web = web
        self.screen = screen

    def route(self, command: ParsedCommand) -> ActionResult:
        """Backward-compatible wrapper returning ActionResult."""
        reply = self.route_reply(command)[0]
        return ActionResult(
            success=reply.status in {ResponseStatus.COMPLETED, ResponseStatus.PARTIALLY_COMPLETED},
            message=reply.message,
            should_stop=reply.should_stop,
        )

    def route_reply(self, command: ParsedCommand) -> tuple[AssistantReply, ScreenObservation | None, UIElement | None]:
        """Dispatch command and return structured AssistantReply plus optional screen context."""
        intent = command.intent

        if intent == IntentType.OPEN_APP:
            res = self.desktop.open_app(command.target)
            return AssistantReply(ResponseStatus.COMPLETED if res.success else ResponseStatus.FAILED, res.message), None, None
        if intent == IntentType.OPEN_FOLDER:
            res = self.desktop.open_folder(command.target)
            return AssistantReply(ResponseStatus.COMPLETED if res.success else ResponseStatus.FAILED, res.message), None, None
        if intent == IntentType.OPEN_WEBSITE:
            res = self.web.open_website(command.target)
            return AssistantReply(ResponseStatus.COMPLETED if res.success else ResponseStatus.FAILED, res.message), None, None
        if intent == IntentType.WEB_SEARCH:
            res = self.web.web_search(command.target)
            return AssistantReply(ResponseStatus.COMPLETED if res.success else ResponseStatus.FAILED, res.message), None, None
        if intent == IntentType.YOUTUBE_SEARCH:
            res = self.web.youtube_search(command.target)
            return AssistantReply(ResponseStatus.COMPLETED if res.success else ResponseStatus.FAILED, res.message), None, None
        if intent == IntentType.GET_TIME:
            res = self.desktop.get_time()
            return AssistantReply(ResponseStatus.COMPLETED, res.message), None, None
        if intent == IntentType.GET_DATE:
            res = self.desktop.get_date()
            return AssistantReply(ResponseStatus.COMPLETED, res.message), None, None
        if intent == IntentType.HELP:
            return AssistantReply(ResponseStatus.COMPLETED, HELP_TEXT), None, None
        if intent == IntentType.STOP_LISTENING:
            return AssistantReply(ResponseStatus.COMPLETED, "Stopping now. Goodbye, sir.", should_stop=True), None, None
        if intent == IntentType.CANCEL_TASK:
            return AssistantReply(ResponseStatus.CANCELLED, "Cancelled."), None, None

        # Screen-aware intents
        if intent in {
            IntentType.OBSERVE_SCREEN,
            IntentType.TYPE_TEXT,
            IntentType.CLICK_ELEMENT,
            IntentType.SCROLL,
            IntentType.PRESS_KEY,
            IntentType.GO_BACK,
            IntentType.PAUSE_MEDIA,
        }:
            if self.screen is None:
                return (
                    AssistantReply(
                        ResponseStatus.UNSUPPORTED_CAPABILITY,
                        "Screen awareness is not configured in this session.",
                    ),
                    None,
                    None,
                )
            if intent == IntentType.OBSERVE_SCREEN:
                obs, reply = self.screen.observe_screen()
                return reply, obs, None
            if intent == IntentType.TYPE_TEXT:
                return self.screen.type_text(command.target, field_name=command.slots.get("field", ""))
            if intent == IntentType.CLICK_ELEMENT:
                return self.screen.click_element(command.target)
            if intent == IntentType.SCROLL:
                return self.screen.scroll(command.target), None, None
            if intent == IntentType.PRESS_KEY:
                return self.screen.press_key(command.target), None, None
            if intent == IntentType.GO_BACK:
                return self.screen.go_back(), None, None
            if intent == IntentType.PAUSE_MEDIA:
                return self.screen.pause_media(), None, None

        return (
            AssistantReply(
                ResponseStatus.UNSUPPORTED_CAPABILITY,
                "I didn't recognize that command yet. Say 'help' to hear what I can do.",
            ),
            None,
            None,
        )
