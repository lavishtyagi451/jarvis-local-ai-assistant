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
        self.rate = rate
        self.volume = volume
        self._fallback = ConsoleTTS(prefix=fallback_prefix)
        self._available = False
        try:
            import pyttsx3  # noqa: F401

            self._available = True
            logger.info("pyttsx3 TTS available (rate=%d, volume=%.2f).", rate, volume)
        except Exception as exc:
            logger.warning("pyttsx3 unavailable (%s); falling back to console output.", exc)

    def speak(self, text: str) -> None:
        print(f"Jarvis: {text}")
        if not self._available:
            return
        try:
            import pyttsx3

            # Re-initializing per utterance avoids pyttsx3/SAPI5 hanging after the first call on Windows.
            engine = pyttsx3.init()
            engine.setProperty("rate", self.rate)
            engine.setProperty("volume", self.volume)
            engine.say(text)
            engine.runAndWait()
            engine.stop()
        except Exception as exc:
            logger.warning("TTS playback error (%s); continuing with text output.", exc)
