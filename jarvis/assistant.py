"""Core Jarvis Local Assistant orchestrator and listening state machine."""

from __future__ import annotations

import logging
import time
from enum import Enum

from jarvis.actions.router import ActionRouter
from jarvis.audio.base import AudioError, AudioSource
from jarvis.commands.models import ActionResult, IntentType, ParsedCommand
from jarvis.commands.parser import CommandParser
from jarvis.config import AssistantConfig
from jarvis.llm import OpenRouterBrain
from jarvis.memory import CommandMemory
from jarvis.speech.base import SpeechRecognizer, TextToSpeech
from jarvis.speech.wake_word import KeywordWakeWordDetector

logger = logging.getLogger("jarvis.assistant")

CONFIRMABLE_INTENTS = {
    IntentType.OPEN_APP,
    IntentType.OPEN_FOLDER,
    IntentType.OPEN_WEBSITE,
    IntentType.WEB_SEARCH,
    IntentType.YOUTUBE_SEARCH,
}

_AFFIRMATIVE_WORDS = {"yes", "yeah", "yep", "sure", "ok", "okay", "do it", "go ahead", "confirm", "please", "yes sir"}
_NEGATIVE_WORDS = {"no", "nope", "cancel", "stop", "don't", "do not", "never mind", "nevermind"}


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
        memory: CommandMemory | None = None,
        llm_brain: OpenRouterBrain | None = None,
    ) -> None:
        self.config = config
        self.parser = parser
        self.router = router
        self.tts = tts
        self.audio_source = audio_source
        self.recognizer = recognizer
        self.wake_detector = wake_detector or KeywordWakeWordDetector(config.wake_word)
        self.memory = memory
        self.llm_brain = llm_brain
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

    def _is_affirmative(self, text: str) -> bool:
        cleaned = text.strip().lower().strip(".,!? ")
        if cleaned in _AFFIRMATIVE_WORDS:
            return True
        return cleaned.startswith(("yes", "yeah", "yep", "sure", "go ahead", "do it"))

    def _is_negative(self, text: str) -> bool:
        cleaned = text.strip().lower().strip(".,!? ")
        if cleaned in _NEGATIVE_WORDS:
            return True
        return cleaned.startswith(("no", "nope", "cancel", "never mind"))

    def _confirm_command(self, interactive_voice: bool = False) -> bool:
        """Ask the user 'Should I do that command?' and return True if approved."""
        self.speak("Should I do that command?")
        if interactive_voice and self.audio_source is not None and self.recognizer is not None:
            reply = self._listen_for_command()
            if reply:
                print(f"u = {reply}")
                return self._is_affirmative(reply) and not self._is_negative(reply)
            return False

        try:
            reply = input("u = ").strip()
        except (EOFError, KeyboardInterrupt):
            return False
        return self._is_affirmative(reply) and not self._is_negative(reply)

    def _execute_parsed(self, parsed: ParsedCommand, interactive_voice: bool = False, confirm: bool = True) -> ActionResult:
        if confirm and self.config.confirm_commands and parsed.intent in CONFIRMABLE_INTENTS:
            if not self._confirm_command(interactive_voice=interactive_voice):
                self.speak("Okay, command cancelled, sir.")
                self._set_state(AssistantState.IDLE)
                return ActionResult(success=False, message="Command cancelled by user.")

        result = self.router.route(parsed)
        self.speak(result.message)
        if result.should_stop:
            self._set_state(AssistantState.STOPPED)
        else:
            self._set_state(AssistantState.IDLE)
        return result

    def _try_learn_or_llm(self, raw_text: str, interactive_voice: bool = False) -> ActionResult:
        """Handle unknown commands via optional OpenRouter LLM brain or alias learning."""
        if self.llm_brain is not None and self.llm_brain.enabled:
            llm_response = self.llm_brain.ask(raw_text)
            if llm_response is not None:
                if llm_response.command is not None:
                    # Save learned phrasing automatically for future offline speed.
                    if self.memory is not None and llm_response.command.intent != IntentType.UNKNOWN:
                        canonical = f"{llm_response.command.intent.value} {llm_response.command.target}".strip()
                        logger.info("LLM mapped '%s' -> %s", raw_text, canonical)
                    if llm_response.reply:
                        self.speak(llm_response.reply)
                    return self._execute_parsed(llm_response.command, interactive_voice=interactive_voice)
                self.speak(llm_response.reply)
                self._set_state(AssistantState.IDLE)
                return ActionResult(success=True, message=llm_response.reply)

        if self.memory is not None and not interactive_voice:
            self.speak(
                "I couldn't perform that command yet, sir. "
                "Type the built-in command I should learn for it, or press Enter to skip."
            )
            try:
                taught = input("teach = ").strip()
            except (EOFError, KeyboardInterrupt):
                taught = ""
            if taught:
                taught_parsed = self.parser.parse(taught)
                if taught_parsed.intent != IntentType.UNKNOWN:
                    self.memory.learn(raw_text, taught, self.config.wake_word)
                    self.speak(f"Got it, sir. I updated my memory and will remember that command.")
                    return self._execute_parsed(taught_parsed, interactive_voice=False)

        msg = "Sorry sir, I didn't understand that command. Say 'help' to hear what I can do."
        self.speak(msg)
        self._set_state(AssistantState.IDLE)
        return ActionResult(success=False, message=msg)

    def handle_text_command(
        self,
        raw_text: str,
        interactive_voice: bool = False,
        confirm: bool = True,
    ) -> ActionResult:
        """Parse, confirm, route, and respond to a single command."""
        self._set_state(AssistantState.PROCESSING)

        candidate_text = raw_text
        if self.memory is not None:
            learned = self.memory.resolve(raw_text, self.config.wake_word)
            if learned:
                logger.info("Resolved learned alias '%s' -> '%s'", raw_text, learned)
                candidate_text = learned

        parsed = self.parser.parse(candidate_text)
        logger.info("Parsed intent=%s target='%s' from '%s'", parsed.intent.value, parsed.target, raw_text)

        if parsed.intent == IntentType.UNKNOWN:
            return self._try_learn_or_llm(raw_text, interactive_voice=interactive_voice)

        return self._execute_parsed(parsed, interactive_voice=interactive_voice, confirm=confirm)

    def run_text_loop(self) -> None:
        """Interactive keyboard/text mode with full voice output."""
        self._set_state(AssistantState.IDLE)
        self.speak(f"{self.config.assistant_name} ready, sir. Type a command or 'stop listening'.")
        while self.state != AssistantState.STOPPED:
            try:
                user_input = input("u = ").strip()
            except (EOFError, KeyboardInterrupt):
                self.speak("Stopping now. Goodbye, sir.")
                self._set_state(AssistantState.STOPPED)
                break

            if not user_input:
                continue

            self.handle_text_command(user_input, interactive_voice=False, confirm=True)

    def _listen_for_command(self, timeout_seconds: float | None = None) -> str | None:
        """Wait for a single spoken command until timeout_seconds elapses."""
        assert self.audio_source is not None and self.recognizer is not None
        wait_time = timeout_seconds if timeout_seconds is not None else self.config.command_timeout_seconds
        deadline = time.monotonic() + wait_time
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

    def _run_awake_session(self) -> None:
        """Stay awake without requiring the wake word until awake_timeout_seconds of silence."""
        while self.state != AssistantState.STOPPED:
            self._set_state(AssistantState.AWAITING_COMMAND)
            command_text = self._listen_for_command(timeout_seconds=self.config.awake_timeout_seconds)
            if not command_text:
                if self.state != AssistantState.STOPPED:
                    self.speak("I haven't heard anything for a while, sir. Going back to sleep.")
                return

            print(f"u = {command_text}")
            self.handle_text_command(command_text, interactive_voice=True, confirm=True)

    def run_voice_loop(self) -> None:
        """Continuous wake-word voice loop with stay-awake session and graceful shutdown."""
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
                    self.handle_text_command(inline_command, interactive_voice=True, confirm=True)
                else:
                    self._set_state(AssistantState.AWAITING_COMMAND)
                    self.speak("Yes, sir.")

                # Stay awake so follow-up commands don't require repeating "Jarvis".
                self._run_awake_session()
        except KeyboardInterrupt:
            logger.info("Voice loop interrupted by user.")
            self.speak("Stopping now. Goodbye, sir.")
        finally:
            self._set_state(AssistantState.STOPPED)
            self.audio_source.stop()
