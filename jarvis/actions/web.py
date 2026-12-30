"""Browser and YouTube search actions using properly encoded URLs."""

from __future__ import annotations

import logging
import webbrowser
from typing import Callable
from urllib.parse import quote_plus

from jarvis.commands.models import ActionResult

logger = logging.getLogger("jarvis.actions.web")


def build_search_url(template: str, query: str) -> str:
    """Safely encode a search query into a URL template."""
    return template.format(query=quote_plus(query.strip()))


class WebActions:
    """Handles opening websites and web/YouTube search results."""

    def __init__(
        self,
        websites: dict[str, str],
        search_engine_url: str = "https://www.google.com/search?q={query}",
        youtube_search_url: str = "https://www.youtube.com/results?search_query={query}",
        open_url_fn: Callable[[str], bool] = webbrowser.open,
    ) -> None:
        self.websites = {k.lower(): v for k, v in websites.items()}
        self.search_engine_url = search_engine_url
        self.youtube_search_url = youtube_search_url
        self._open_url = open_url_fn

    def open_website(self, name_or_url: str) -> ActionResult:
        key = name_or_url.strip().lower()
        if key in self.websites:
            url = self.websites[key]
        elif key.startswith(("http://", "https://")):
            url = name_or_url.strip()
        else:
            return ActionResult(success=False, message=f"I don't have a URL configured for '{name_or_url}'.")

        try:
            self._open_url(url)
            logger.info("Opened website: %s", url)
            return ActionResult(success=True, message=f"Opening {name_or_url}.")
        except Exception as exc:
            logger.error("Failed to open website %s: %s", url, exc)
            return ActionResult(success=False, message=f"Sorry, I couldn't open {name_or_url}.")

    def web_search(self, query: str) -> ActionResult:
        if not query.strip():
            return ActionResult(success=False, message="What would you like me to search for?")
        url = build_search_url(self.search_engine_url, query)
        try:
            self._open_url(url)
            logger.info("Opened web search for '%s': %s", query, url)
            return ActionResult(success=True, message=f"Searching the web for {query}.")
        except Exception as exc:
            logger.error("Failed to open web search %s: %s", url, exc)
            return ActionResult(success=False, message="Sorry, I couldn't open the browser for that search.")

    def youtube_search(self, query: str) -> ActionResult:
        if not query.strip():
            return ActionResult(success=False, message="What would you like me to look up on YouTube?")
        url = build_search_url(self.youtube_search_url, query)
        try:
            self._open_url(url)
            logger.info("Opened YouTube search for '%s': %s", query, url)
            return ActionResult(
                success=True,
                message=(
                    f"Opening YouTube search results for {query}. "
                    "Direct playback is unavailable, so I opened the matching results."
                ),
            )
        except Exception as exc:
            logger.error("Failed to open YouTube search %s: %s", url, exc)
            return ActionResult(success=False, message="Sorry, I couldn't open YouTube search results.")
