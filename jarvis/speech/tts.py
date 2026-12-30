"""Text-to-speech implementations: local pyttsx3 (Windows SAPI5) and console fallback."""

from __future__ import annotations

import logging
import threading

logger = logging.getLogger("jarvis.speech.tts")


class ConsoleTTS:
    """Simple stdout fallback for text mode and environments without audio."""

    def __init__(self, prefix: str = "Jarvis") -> None:
        self.prefix = prefix

    def speak(self, text: str) -> None:
        clean = str(text or "").strip()
        if not clean or clean.lower() in {"none", "null", "undefined"}:
            return
        print(f"{self.prefix}: {clean}")

    def stop(self) -> None:
        pass

    def close(self) -> None:
        pass


class Pyttsx3TTS:
    """Offline local text-to-speech using pyttsx3 (Windows SAPI5 by default)."""

    def __init__(
        self,
        rate: int = 190,
        volume: float = 1.0,
        fallback_prefix: str = "Jarvis",
        blocking: bool = True,
    ) -> None:
        self.rate = rate
        self.volume = volume
        self.blocking = blocking
        self.prefix = fallback_prefix
        self._available = False
        self._lock = threading.Lock()
        try:
            import pyttsx3  # noqa: F401

            self._available = True
            logger.info("pyttsx3 TTS available (rate=%d, volume=%.2f).", rate, volume)
        except Exception as exc:
            logger.warning("pyttsx3 unavailable (%s); falling back to console output.", exc)

    def speak(self, text: str, wait: bool | None = None) -> None:
        clean = str(text or "").strip()
        if not clean or clean.lower() in {"none", "null", "undefined"}:
            return
        print(f"{self.prefix}: {clean}", flush=True)
        if not self._available:
            return

        with self._lock:
            try:
                import pyttsx3

                # Fresh engine per utterance on the calling thread avoids SAPI5 silent-after-first-call
                # and background-thread COM apartment errors on Windows.
                engine = pyttsx3.init()
                engine.setProperty("rate", self.rate)
                engine.setProperty("volume", self.volume)
                engine.say(text)
                engine.runAndWait()
                engine.stop()
            except Exception as exc:
                logger.warning("TTS playback error (%s); continuing with text output.", exc)

    def stop(self) -> None:
        pass

    def close(self) -> None:
        pass
