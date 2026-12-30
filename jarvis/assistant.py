"""Core Jarvis Local Assistant orchestrator and listening state machine."""

from __future__ import annotations

import logging
import time
from enum import Enum

from jarvis.actions.router import ActionRouter
from jarvis.audio.base import AudioError, AudioSource
from jarvis.commands.models import ActionResult
from jarvis.commands.parser import CommandParser
from jarvis.config import AssistantConfig
from jarvis.speech.base import SpeechRecognizer, TextToSpeech
from jarvis.speech.wake_word import KeywordWakeWordDetector

logger = logging.getLogger("jarvis.assistant")


class AssistantState(str, Enum):
    IDLE = "idle"
    LISTENING_FOR_WAKE_WORD = "listening_for_wake_word"
    AWAITING_COMMAND = "awaiting_command"
    PROCESSING = "processing"
    SPEAKING = "speaking"
    STOPPED = "stopped"


class JarvisAssistant:
    """Coordinates audio capture, wake-word detection, command parsing, actions, and TTS."""

    def __init__(
        self,
        config: AssistantConfig,
        parser: CommandParser,
        router: ActionRouter,
        tts: TextToSpeech,
        audio_source: AudioSource | None = None,
        recognizer: SpeechRecognizer | None = None,
        wake_detector: KeywordWakeWordDetector | None = None,
    ) -> None:
        self.config = config
        self.parser = parser
        self.router = router
        self.tts = tts
        self.audio_source = audio_source
        self.recognizer = recognizer
        self.wake_detector = wake_detector or KeywordWakeWordDetector(config.wake_word)
        self.state = AssistantState.IDLE
        self._last_speech_end = 0.0

    def _set_state(self, new_state: AssistantState) -> None:
        if self.state != new_state:
            logger.debug("State transition: %s -> %s", self.state.value, new_state.value)
            self.state = new_state

    def speak(self, text: str) -> None:
        """Speak text while preventing self-triggering via buffer clearing and cooldown."""
        previous_state = self.state
        self._set_state(AssistantState.SPEAKING)
        try:
            self.tts.speak(text)
        finally:
            self._last_speech_end = time.monotonic()
            if self.audio_source is not None:
                self.audio_source.clear_buffer()
            if self.recognizer is not None:
                self.recognizer.reset()
            if previous_state != AssistantState.STOPPED:
                self._set_state(previous_state)

    def _in_echo_cooldown(self) -> bool:
        return (time.monotonic() - self._last_speech_end) < self.config.post_speech_cooldown_seconds

    def handle_text_command(self, raw_text: str) -> ActionResult:
        """Parse, route, and respond to a single text command."""
        self._set_state(AssistantState.PROCESSING)
        parsed = self.parser.parse(raw_text)
        logger.info("Parsed intent=%s target='%s' from '%s'", parsed.intent.value, parsed.target, raw_text)
        result = self.router.route(parsed)
        self.speak(result.message)
        if result.should_stop:
            self._set_state(AssistantState.STOPPED)
        else:
            self._set_state(AssistantState.IDLE)
        return result

    def run_text_loop(self) -> None:
        """Interactive keyboard/text mode requiring no microphone."""
        self._set_state(AssistantState.IDLE)
        self.speak(f"{self.config.assistant_name} ready in text mode. Type a command or 'stop listening'.")
        while self.state != AssistantState.STOPPED:
            try:
                user_input = input("You: ").strip()
            except (EOFError, KeyboardInterrupt):
                self.speak("Stopping now. Goodbye.")
                self._set_state(AssistantState.STOPPED)
                break

            if not user_input:
                continue

            self.handle_text_command(user_input)

    def _listen_for_command(self) -> str | None:
        """Wait for a single spoken command until command_timeout_seconds elapses."""
        assert self.audio_source is not None and self.recognizer is not None
        deadline = time.monotonic() + self.config.command_timeout_seconds
        self.recognizer.reset()

        while time.monotonic() < deadline and self.state != AssistantState.STOPPED:
            chunk = self.audio_source.read(timeout=0.3)
            if chunk is None:
                continue
            if self._in_echo_cooldown():
                continue
            transcript = self.recognizer.accept_audio(chunk)
            if transcript:
                return transcript
        return None

    def run_voice_loop(self) -> None:
        """Continuous wake-word voice loop with graceful shutdown."""
        if self.audio_source is None or self.recognizer is None:
            raise AudioError("Voice mode requires both an audio source and a speech recognizer.")

        self.audio_source.start()
        self._set_state(AssistantState.LISTENING_FOR_WAKE_WORD)
        self.speak(f"{self.config.assistant_name} is online. Say '{self.config.wake_word}' to wake me.")

        try:
            while self.state != AssistantState.STOPPED:
                self._set_state(AssistantState.LISTENING_FOR_WAKE_WORD)
                chunk = self.audio_source.read(timeout=0.4)
                if chunk is None or self._in_echo_cooldown():
                    continue

                transcript = self.recognizer.accept_audio(chunk)
                candidate = transcript or self.recognizer.partial_result()
                if not candidate or not self.wake_detector.detect(candidate):
                    continue

                # Check if the user spoke the command in the same breath: "Jarvis, open Chrome"
                inline_command = self.wake_detector.strip_wake_word(transcript or "")
                self.recognizer.reset()

                if inline_command:
                    print(f"u = {inline_command}")
                    self.handle_text_command(inline_command)
                    continue

                self._set_state(AssistantState.AWAITING_COMMAND)
                self.speak("Yes? I'm listening.")
                command_text = self._listen_for_command()
                if not command_text:
                    self.speak("I didn't hear a command. Going back to sleep.")
                    continue

                print(f"u = {command_text}")
                self.handle_text_command(command_text)
        except KeyboardInterrupt:
            logger.info("Voice loop interrupted by user.")
            self.speak("Stopping now. Goodbye.")
        finally:
            self._set_state(AssistantState.STOPPED)
            self.audio_source.stop()
