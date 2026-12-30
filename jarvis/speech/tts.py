"""Text-to-speech implementations: local pyttsx3 and console fallback."""

from __future__ import annotations

import logging

logger = logging.getLogger("jarvis.speech.tts")


class ConsoleTTS:
    """Simple stdout fallback for text mode and environments without audio."""

    def __init__(self, prefix: str = "Jarvis") -> None:
        self.prefix = prefix

    def speak(self, text: str) -> None:
        print(f"{self.prefix}: {text}")


class Pyttsx3TTS:
    """Offline local text-to-speech using pyttsx3 (Windows SAPI5 by default)."""

    def __init__(self, rate: int = 180, volume: float = 1.0, fallback_prefix: str = "Jarvis") -> None:
        self._fallback = ConsoleTTS(prefix=fallback_prefix)
        self._engine = None
        try:
            import pyttsx3

            engine = pyttsx3.init()
            engine.setProperty("rate", rate)
            engine.setProperty("volume", volume)
            self._engine = engine
            logger.info("Initialized pyttsx3 TTS engine (rate=%d, volume=%.2f).", rate, volume)
        except Exception as exc:
            logger.warning("pyttsx3 unavailable (%s); falling back to console output.", exc)

    def speak(self, text: str) -> None:
        print(f"Jarvis: {text}")
        if self._engine is None:
            return
        try:
            self._engine.say(text)
            self._engine.runAndWait()
        except Exception as exc:
            logger.warning("TTS playback error (%s); continuing with text output.", exc)
