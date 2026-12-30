"""Swappable interfaces for STT, TTS, and wake-word detection."""

from __future__ import annotations

from typing import Protocol


class SpeechError(RuntimeError):
    """Raised when a speech recognition or synthesis engine fails to initialize."""


class SpeechRecognizer(Protocol):
    """Converts streaming PCM audio chunks into text transcripts."""

    def accept_audio(self, pcm_bytes: bytes) -> str | None: ...

    def partial_result(self) -> str: ...

    def reset(self) -> None: ...


class TextToSpeech(Protocol):
    """Outputs assistant responses as speech or text."""

    def speak(self, text: str) -> None: ...


class WakeWordDetector(Protocol):
    """Detects a wake word from a partial or final transcript."""

    def detect(self, transcript: str) -> bool: ...
