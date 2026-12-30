"""Tests for app registry, web URL encoding, desktop actions, and router."""

import unittest
from datetime import datetime
from unittest.mock import MagicMock

from jarvis.actions.app_registry import AppRegistry
from jarvis.actions.desktop import DesktopActions
from jarvis.actions.router import ActionRouter
from jarvis.actions.web import WebActions, build_search_url
from jarvis.commands.parser import CommandParser


class TestActions(unittest.TestCase):
    def test_app_registry_lookup(self) -> None:
        registry = AppRegistry({"Chrome": ["chrome.exe"], "Custom": ["C:\\Apps\\custom.exe"]})
        self.assertEqual(registry.lookup("chrome"), ["chrome.exe"])
        self.assertEqual(registry.lookup("CUSTOM"), ["C:\\Apps\\custom.exe"])
        self.assertIsNone(registry.lookup("unknown_app"))

    def test_build_search_url_encoding(self) -> None:
        url = build_search_url("https://www.google.com/search?q={query}", "Python decorators & args")
        self.assertEqual(url, "https://www.google.com/search?q=Python+decorators+%26+args")

    def test_web_actions_mocked_browser(self) -> None:
        open_url = MagicMock(return_value=True)
        web = WebActions({"youtube": "https://www.youtube.com"}, open_url_fn=open_url)

        res_site = web.open_website("youtube")
        self.assertTrue(res_site.success)
        open_url.assert_called_with("https://www.youtube.com")

        res_search = web.web_search("Python decorators")
        self.assertTrue(res_search.success)
        open_url.assert_called_with("https://www.google.com/search?q=Python+decorators")

        res_yt = web.youtube_search("lo-fi music")
        self.assertTrue(res_yt.success)
        self.assertIn("Direct playback is unavailable", res_yt.message)
        open_url.assert_called_with("https://www.youtube.com/results?search_query=lo-fi+music")

    def test_desktop_time_and_date(self) -> None:
        fixed = datetime(2026, 5, 4, 14, 5)
        registry = AppRegistry({})
        desktop = DesktopActions(registry, popen_fn=MagicMock(), now_fn=lambda: fixed)

        self.assertEqual(desktop.get_time().message, "It is 2:05 PM.")
        self.assertEqual(desktop.get_date().message, "Today is Monday, May 4, 2026.")

    def test_open_app_missing(self) -> None:
        registry = AppRegistry({})
        desktop = DesktopActions(registry, popen_fn=MagicMock())
        result = desktop.open_app("photoshop")
        self.assertFalse(result.success)
        self.assertIn("config.json", result.message)

    def test_router_unknown_command(self) -> None:
        parser = CommandParser()
        router = ActionRouter(DesktopActions(AppRegistry({})), WebActions({}))
        result = router.route(parser.parse("Jarvis, sing a song"))
        self.assertFalse(result.success)


if __name__ == "__main__":
    unittest.main()
