"""Tests for command normalization and intent recognition."""

import unittest

from jarvis.commands.models import IntentType
from jarvis.commands.parser import CommandParser, normalize_command


class TestCommandParser(unittest.TestCase):
    def setUp(self) -> None:
        self.parser = CommandParser(wake_word="jarvis", known_websites={"youtube", "google", "github"})

    def test_normalize_strips_wake_word_and_punctuation(self) -> None:
        self.assertEqual(normalize_command("Jarvis, open Chrome!"), "open chrome")
        self.assertEqual(normalize_command("Hey Jarvis, please search for decorators?"), "search for decorators")

    def test_open_app_intents(self) -> None:
        for phrase, target in [
            ("Jarvis, open Chrome.", "chrome"),
            ("Jarvis, open Notepad.", "notepad"),
            ("Jarvis, open Calculator.", "calculator"),
            ("Jarvis, open VS Code.", "vs code"),
        ]:
            parsed = self.parser.parse(phrase)
            self.assertEqual(parsed.intent, IntentType.OPEN_APP)
            self.assertEqual(parsed.target, target)

    def test_open_website(self) -> None:
        parsed = self.parser.parse("Jarvis, open YouTube.")
        self.assertEqual(parsed.intent, IntentType.OPEN_WEBSITE)
        self.assertEqual(parsed.target, "youtube")

    def test_web_search(self) -> None:
        parsed = self.parser.parse("Jarvis, search for Python decorators.")
        self.assertEqual(parsed.intent, IntentType.WEB_SEARCH)
        self.assertEqual(parsed.target, "python decorators")

    def test_youtube_search(self) -> None:
        parsed = self.parser.parse("Jarvis, play lo-fi music on YouTube.")
        self.assertEqual(parsed.intent, IntentType.YOUTUBE_SEARCH)
        self.assertEqual(parsed.target, "lo-fi music")

        compound = self.parser.parse("open YouTube and search for anti gravity full course")
        self.assertEqual(compound.intent, IntentType.YOUTUBE_SEARCH)
        self.assertEqual(compound.target, "anti gravity full course")

    def test_time_and_date(self) -> None:
        self.assertEqual(self.parser.parse("Jarvis, what time is it?").intent, IntentType.GET_TIME)
        self.assertEqual(self.parser.parse("Jarvis, what is today's date?").intent, IntentType.GET_DATE)

    def test_open_folder(self) -> None:
        parsed = self.parser.parse("Jarvis, open my Downloads folder.")
        self.assertEqual(parsed.intent, IntentType.OPEN_FOLDER)
        self.assertEqual(parsed.target, "downloads")

    def test_stop_listening(self) -> None:
        self.assertEqual(self.parser.parse("Jarvis, stop listening.").intent, IntentType.STOP_LISTENING)

    def test_unknown_command(self) -> None:
        parsed = self.parser.parse("Jarvis, make me a sandwich.")
        self.assertEqual(parsed.intent, IntentType.UNKNOWN)
        self.assertEqual(self.parser.parse("").intent, IntentType.UNKNOWN)


if __name__ == "__main__":
    unittest.main()
