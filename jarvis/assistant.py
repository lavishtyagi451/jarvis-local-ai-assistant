"""Core Jarvis Local Assistant orchestrator: low-latency voice, screen-aware actions, LLM reasoning, and multi-step tasks."""

from __future__ import annotations

import logging
import time
from enum import Enum

from jarvis.actions.router import ActionRouter
from jarvis.audio.base import AudioError, AudioSource
from jarvis.commands.confirmation import ConfirmationPolicy
from jarvis.commands.models import ActionResult, IntentType, ParsedCommand
from jarvis.commands.parser import CommandParser
from jarvis.config import AssistantConfig
from jarvis.context import SessionContext
from jarvis.dev_proposals import generate_improvement_proposal
from jarvis.llm import LLMProvider
from jarvis.memory import CapabilityStore, CommandMemory, PreferenceStore
from jarvis.metrics import LatencyTracker
from jarvis.prompt_enhancer import PromptEnhancer
from jarvis.responses import AssistantReply, ResponseStatus, sanitize_reply
from jarvis.speech.base import SpeechRecognizer, TextToSpeech
from jarvis.speech.wake_word import KeywordWakeWordDetector
from jarvis.tasks import TaskExecutor, decompose_multi_step_command

logger = logging.getLogger("jarvis.assistant")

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
    """Coordinates audio capture, wake-word detection, screen awareness, LLM planning, and TTS."""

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
        llm_brain: LLMProvider | None = None,
        fallback_llm: LLMProvider | None = None,
        confirmation_policy: ConfirmationPolicy | None = None,
        context: SessionContext | None = None,
        task_executor: TaskExecutor | None = None,
        preferences: PreferenceStore | None = None,
        capabilities: CapabilityStore | None = None,
        metrics: LatencyTracker | None = None,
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
        self.fallback_llm = fallback_llm
        self.confirmation_policy = confirmation_policy or ConfirmationPolicy(
            confirm_consequential=config.confirm_consequential,
            confirm_all=config.confirm_commands,
        )
        self.context = context or SessionContext()
        self.task_executor = task_executor or TaskExecutor()
        self.preferences = preferences
        self.capabilities = capabilities
        self.metrics = metrics or LatencyTracker()
        self.prompt_enhancer = PromptEnhancer(config.wake_word)
        self.state = AssistantState.IDLE
        self._last_speech_end = 0.0

    def _set_state(self, new_state: AssistantState) -> None:
        if self.state != new_state:
            logger.debug("State transition: %s -> %s", self.state.value, new_state.value)
            self.state = new_state

    def speak(self, text: str) -> None:
        """Speak sanitized text while suppressing self-triggering on the microphone."""
        safe = sanitize_reply(text, "")
        if not safe:
            return
        previous_state = self.state
        self._set_state(AssistantState.SPEAKING)
        try:
            self.tts.speak(safe)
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

    def _confirm_prompt(self, prompt: str, interactive_voice: bool = False) -> bool:
        self.speak(prompt)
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

    def cancel_current_task(self) -> None:
        self.task_executor.cancel()
        if hasattr(self.tts, "stop"):
            try:
                self.tts.stop()
            except Exception:
                pass

    def _resolve_followup(self, raw_text: str) -> str:
        lower = raw_text.strip().lower().strip(".,!? ")
        if lower in {"try again", "do that again", "do the same thing", "repeat"} and self.context.last_command is not None:
            return self.context.last_command.raw_text
        if lower in {"click that", "open that"} and self.context.last_element is not None and self.context.last_element.text:
            return f"click {self.context.last_element.text}"
        return raw_text

    def _query_llm(self, raw_text: str, screen_summary: str = ""):
        """Enhance raw input and query primary/fallback LLM providers."""
        enhanced = self.prompt_enhancer.enhance(
            raw_text,
            context=self.context,
            screen_summary=screen_summary,
        )
        context_summary = self.context.summarize_for_llm()
        for provider in (self.llm_brain, self.fallback_llm):
            if provider is None or not provider.enabled:
                continue
            with self.metrics.measure("llm_inference_ms"):
                response = provider.ask(
                    enhanced.formatted_prompt,
                    context_summary=context_summary,
                    screen_summary=screen_summary,
                )
            if response is not None:
                return response
        return None

    def _execute_single(
        self,
        parsed: ParsedCommand,
        interactive_voice: bool = False,
        confirm: bool = True,
        speak_result: bool = True,
    ) -> AssistantReply:
        if parsed.intent == IntentType.CANCEL_TASK:
            self.cancel_current_task()
            reply = AssistantReply(ResponseStatus.CANCELLED, "Cancelled.")
            if speak_result:
                self.speak(reply.message)
            return reply

        if parsed.intent == IntentType.MEMORY_INSPECT:
            msg = self.preferences.inspect_summary() if self.preferences else "No persistent preferences configured."
            reply = AssistantReply(ResponseStatus.COMPLETED, msg)
            if speak_result:
                self.speak(reply.message)
            return reply

        if parsed.intent == IntentType.MEMORY_CLEAR:
            if self.preferences:
                self.preferences.clear()
            if self.memory:
                self.memory.clear()
            self.context.clear()
            reply = AssistantReply(ResponseStatus.COMPLETED, "Cleared session context and stored preferences.")
            if speak_result:
                self.speak(reply.message)
            return reply

        if confirm:
            decision = self.confirmation_policy.evaluate(parsed)
            if decision.needs_confirmation:
                if not self._confirm_prompt(decision.prompt or "Should I do that command?", interactive_voice=interactive_voice):
                    reply = AssistantReply(ResponseStatus.CANCELLED, "Okay, command cancelled, sir.")
                    if speak_result:
                        self.speak(reply.message)
                    return reply
            elif decision.needs_clarification and parsed.intent != IntentType.UNKNOWN:
                reply = AssistantReply(ResponseStatus.NEEDS_CLARIFICATION, decision.prompt)
                if speak_result:
                    self.speak(reply.message)
                return reply

        with self.metrics.measure("action_execution_ms"):
            reply, obs, el = self.router.route_reply(parsed)

        if obs is not None:
            self.context.update_screen(obs, element=el)
        if parsed.intent == IntentType.TYPE_TEXT and reply.status in {ResponseStatus.COMPLETED, ResponseStatus.PARTIALLY_COMPLETED}:
            self.context.last_typed_text = parsed.target
        if parsed.intent in {IntentType.WEB_SEARCH, IntentType.YOUTUBE_SEARCH}:
            self.context.last_search_query = parsed.target

        if reply.status == ResponseStatus.FAILED:
            self.context.last_failure_reason = reply.message
            if self.capabilities is not None:
                self.capabilities.record_failure(str(reply.data.get("failure") or parsed.intent.value))
            # Helpful bounded recovery suggestion when no search field is visible on YouTube.
            if parsed.intent == IntentType.TYPE_TEXT and "youtube" in self.context.active_window_title.lower():
                reply = AssistantReply(
                    ResponseStatus.FAILED,
                    "I can't find a search field on this screen. I can open YouTube's search page directly if you'd like.",
                    data=reply.data,
                )
        else:
            self.context.last_failure_reason = ""

        if speak_result:
            self.speak(reply.message)
        if reply.should_stop:
            self._set_state(AssistantState.STOPPED)
        else:
            self._set_state(AssistantState.IDLE)
        return reply

    def _run_multi_step(self, commands: list[ParsedCommand], interactive_voice: bool = False) -> AssistantReply:
        self.task_executor.reset_cancel()

        def runner(cmd: ParsedCommand) -> AssistantReply:
            return self._execute_single(cmd, interactive_voice=interactive_voice, confirm=True, speak_result=False)

        task_res = self.task_executor.run(
            commands,
            step_runner=runner,
            progress_cb=lambda msg: self.speak(msg),
        )
        reply = AssistantReply(
            status=task_res.status,
            message=task_res.message,
            should_stop=any(r.should_stop for r in task_res.step_replies),
            data={"completed_steps": task_res.completed_steps, "total_steps": task_res.total_steps},
        )
        self.speak(reply.message)
        if reply.should_stop:
            self._set_state(AssistantState.STOPPED)
        else:
            self._set_state(AssistantState.IDLE)
        return reply

    def _handle_unknown(self, raw_text: str, interactive_voice: bool = False) -> AssistantReply:
        screen_summary = ""
        fresh_obs = self.context.get_fresh_screen()
        if fresh_obs is None and self.router.screen is not None and any(
            k in raw_text.lower() for k in ("screen", "this", "that", "here", "button", "field", "search", "video", "click")
        ):
            with self.metrics.measure("screen_observation_ms"):
                fresh_obs = self.router.screen.observer.observe(use_ocr_fallback=False)
                self.context.update_screen(fresh_obs)
        if fresh_obs is not None:
            screen_summary = fresh_obs.summarize(max_items=15)

        llm_response = self._query_llm(raw_text, screen_summary=screen_summary)
        if llm_response is not None:
            if llm_response.unsupported:
                proposal = generate_improvement_proposal(raw_text)
                if self.capabilities is not None:
                    self.capabilities.record_missing(proposal.missing_capability)
                msg = (
                    f"{llm_response.reply} I can propose an extension to add that capability if you want."
                    if not self.config.developer_mode
                    else f"{llm_response.reply} {proposal.format_summary()}"
                )
                reply = AssistantReply(ResponseStatus.UNSUPPORTED_CAPABILITY, msg)
                self.speak(reply.message)
                self._set_state(AssistantState.IDLE)
                return reply

            if llm_response.steps:
                if llm_response.reply:
                    self.speak(llm_response.reply)
                return self._run_multi_step(llm_response.steps, interactive_voice=interactive_voice)

            if llm_response.command is not None:
                return self._execute_single(llm_response.command, interactive_voice=interactive_voice, confirm=True)

            reply = AssistantReply(ResponseStatus.COMPLETED, sanitize_reply(llm_response.reply, "I'm not sure how to answer that yet, sir."))
            self.speak(reply.message)
            self._set_state(AssistantState.IDLE)
            return reply

        # Offline / no-LLM fallback with helpful capability explanation (never "None").
        if any(k in raw_text.lower() for k in ("organize", "tab", "email", "message", "whatsapp", "schedule", "remind")):
            proposal = generate_improvement_proposal(raw_text)
            if self.capabilities is not None:
                self.capabilities.record_missing(proposal.missing_capability)
            msg = (
                "I don't have that capability yet, sir. I can propose an extension to my code if you want."
                if not self.config.developer_mode
                else f"I don't have that capability yet. {proposal.format_summary()}"
            )
            reply = AssistantReply(ResponseStatus.UNSUPPORTED_CAPABILITY, msg)
            self.speak(reply.message)
            self._set_state(AssistantState.IDLE)
            return reply

        if self.memory is not None and not interactive_voice:
            self.speak(
                "I don't understand that yet, sir. "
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
                    self.speak("Got it, sir. I've updated my command memory.")
                    return self._execute_single(taught_parsed, interactive_voice=False, confirm=True)

        msg = "I didn't understand that command yet, sir. Say 'help' to hear what I can do."
        reply = AssistantReply(ResponseStatus.UNSUPPORTED_CAPABILITY, msg)
        self.speak(reply.message)
        self._set_state(AssistantState.IDLE)
        return reply

    def handle_command(
        self,
        raw_text: str,
        interactive_voice: bool = False,
        confirm: bool = True,
    ) -> AssistantReply:
        """Full fast-path + screen + LLM command pipeline returning AssistantReply."""
        with self.metrics.measure("total_command_ms"):
            self._set_state(AssistantState.PROCESSING)
            resolved_text = self._resolve_followup(raw_text)

            candidate_text = resolved_text
            if self.memory is not None:
                learned = self.memory.resolve(resolved_text, self.config.wake_word)
                if learned:
                    logger.info("Resolved learned alias '%s' -> '%s'", resolved_text, learned)
                    candidate_text = learned

            with self.metrics.measure("route_parse_ms"):
                parsed = self.parser.parse(candidate_text)
            logger.info("Parsed intent=%s target='%s' from '%s'", parsed.intent.value, parsed.target, raw_text)

            if parsed.intent == IntentType.MULTI_STEP:
                steps = decompose_multi_step_command(candidate_text, self.parser.parse)
                if len(steps) >= 2:
                    reply = self._run_multi_step(steps, interactive_voice=interactive_voice)
                    self.context.record_turn(raw_text, reply.message, parsed)
                    return reply

            if parsed.intent == IntentType.UNKNOWN:
                reply = self._handle_unknown(resolved_text, interactive_voice=interactive_voice)
                self.context.record_turn(raw_text, reply.message, None)
                return reply

            reply = self._execute_single(parsed, interactive_voice=interactive_voice, confirm=confirm)
            self.context.record_turn(raw_text, reply.message, parsed)
            return reply

    def handle_text_command(
        self,
        raw_text: str,
        interactive_voice: bool = False,
        confirm: bool = True,
    ) -> ActionResult:
        """Backward-compatible wrapper returning ActionResult."""
        reply = self.handle_command(raw_text, interactive_voice=interactive_voice, confirm=confirm)
        return ActionResult(
            success=reply.status in {ResponseStatus.COMPLETED, ResponseStatus.PARTIALLY_COMPLETED},
            message=reply.message,
            should_stop=reply.should_stop,
        )

    def run_text_loop(self) -> None:
        """Interactive keyboard/text mode with full voice output."""
        self._set_state(AssistantState.IDLE)
        self.speak(f"{self.config.assistant_name} ready, sir. Type a command or 'stop listening'.")
        try:
            while self.state != AssistantState.STOPPED:
                try:
                    user_input = input("u = ").strip()
                except (EOFError, KeyboardInterrupt):
                    self.speak("Stopping now. Goodbye, sir.")
                    self._set_state(AssistantState.STOPPED)
                    break
                if not user_input:
                    continue
                self.handle_command(user_input, interactive_voice=False, confirm=True)
        finally:
            if hasattr(self.tts, "close"):
                try:
                    self.tts.close()
                except Exception:
                    pass

    def _listen_for_command(self, timeout_seconds: float | None = None) -> str | None:
        """Wait for a single spoken command until timeout_seconds elapses."""
        assert self.audio_source is not None and self.recognizer is not None
        wait_time = timeout_seconds if timeout_seconds is not None else self.config.command_timeout_seconds
        deadline = time.monotonic() + wait_time
        self.recognizer.reset()

        while time.monotonic() < deadline and self.state != AssistantState.STOPPED:
            chunk = self.audio_source.read(timeout=0.25)
            if chunk is None or self._in_echo_cooldown():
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
            print(f"u = {command_text}", flush=True)
            self.handle_command(command_text, interactive_voice=True, confirm=True)

    def _wait_for_inline_final(self, grace_seconds: float = 2.0) -> str | None:
        """If the wake word triggered on a partial hypothesis, wait briefly for the full utterance."""
        assert self.audio_source is not None and self.recognizer is not None
        deadline = time.monotonic() + grace_seconds
        while time.monotonic() < deadline and self.state != AssistantState.STOPPED:
            chunk = self.audio_source.read(timeout=0.2)
            if chunk is None:
                continue
            final_text = self.recognizer.accept_audio(chunk)
            if final_text:
                return final_text
        return self.recognizer.partial_result() or None

    def run_voice_loop(self) -> None:
        """Continuous low-latency wake-word voice loop with inline command capture."""
        if self.audio_source is None or self.recognizer is None:
            raise AudioError("Voice mode requires both an audio source and a speech recognizer.")

        self.audio_source.start()
        self._set_state(AssistantState.LISTENING_FOR_WAKE_WORD)
        self.speak(f"{self.config.assistant_name} is online [mic active]. Say '{self.config.wake_word}' to wake me.")

        try:
            while self.state != AssistantState.STOPPED:
                self._set_state(AssistantState.LISTENING_FOR_WAKE_WORD)
                chunk = self.audio_source.read(timeout=0.3)
                if chunk is None or self._in_echo_cooldown():
                    continue

                with self.metrics.measure("wake_check_ms"):
                    transcript = self.recognizer.accept_audio(chunk)
                    candidate = transcript or self.recognizer.partial_result()
                    detected = bool(candidate and self.wake_detector.detect(candidate))
                if not detected:
                    continue

                # If wake word matched only a partial hypothesis, grab the rest of the same utterance.
                if transcript is None:
                    transcript = self._wait_for_inline_final(grace_seconds=0.7) or candidate

                inline_command = self.wake_detector.strip_wake_word(transcript or "")
                self.recognizer.reset()

                if inline_command:
                    print(f"u = {inline_command}", flush=True)
                    self.handle_command(inline_command, interactive_voice=True, confirm=True)
                else:
                    self._set_state(AssistantState.AWAITING_COMMAND)
                    self.speak("Yes, sir.")

                self._run_awake_session()
        except KeyboardInterrupt:
            logger.info("Voice loop interrupted by user.")
            self.cancel_current_task()
            self.speak("Stopping now. Goodbye, sir.")
        finally:
            self._set_state(AssistantState.STOPPED)
            self.audio_source.stop()
            if hasattr(self.tts, "close"):
                try:
                    self.tts.close()
                except Exception:
                    pass
