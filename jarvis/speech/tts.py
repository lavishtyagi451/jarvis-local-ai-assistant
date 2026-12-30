"""Text-to-speech implementations: local non-blocking pyttsx3 and console fallback."""

from __future__ import annotations

import logging
import queue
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
    """Offline local text-to-speech using a persistent pyttsx3 worker thread (non-blocking)."""

    def __init__(
        self,
        rate: int = 185,
        volume: float = 1.0,
        fallback_prefix: str = "Jarvis",
        blocking: bool = True,
    ) -> None:
        self.rate = rate
        self.volume = volume
        self.blocking = blocking
        self.prefix = fallback_prefix
        self._available = False
        self._is_speaking = threading.Event()
        self._queue: queue.Queue[tuple[str, threading.Event | None] | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._engine = None

        try:
            import pyttsx3  # noqa: F401

            self._available = True
            self._thread = threading.Thread(target=self._worker, name="jarvis-tts", daemon=True)
            self._thread.start()
            logger.info("pyttsx3 TTS worker started (rate=%d, volume=%.2f).", rate, volume)
        except Exception as exc:
            logger.warning("pyttsx3 unavailable (%s); falling back to console output.", exc)

    @property
    def is_speaking(self) -> bool:
        return self._is_speaking.is_set()

    def _init_engine(self):  # type: ignore[no-untyped-def]
        import pyttsx3

        engine = pyttsx3.init()
        engine.setProperty("rate", self.rate)
        engine.setProperty("volume", self.volume)
        return engine

    def _worker(self) -> None:
        # Windows SAPI5 COM objects must be initialized on the thread that uses them.
        try:
            import pythoncom

            pythoncom.CoInitialize()
        except Exception:
            pass

        try:
            self._engine = self._init_engine()
        except Exception as exc:
            logger.warning("Could not initialize pyttsx3 engine on worker thread: %s", exc)
            self._available = False

        while True:
            item = self._queue.get()
            if item is None:
                break
            text, done_event = item
            try:
                if self._available:
                    self._is_speaking.set()
                    if self._engine is None:
                        self._engine = self._init_engine()
                    self._engine.say(text)
                    self._engine.runAndWait()
            except Exception as exc:
                logger.warning("TTS playback error (%s); recreating engine next turn.", exc)
                self._engine = None
            finally:
                self._is_speaking.clear()
                if done_event is not None:
                    done_event.set()

        if self._engine is not None:
            try:
                self._engine.stop()
            except Exception:
                pass
            self._engine = None

    def speak(self, text: str, wait: bool | None = None) -> None:
        clean = str(text or "").strip()
        if not clean or clean.lower() in {"none", "null", "undefined"}:
            return
        print(f"{self.prefix}: {clean}", flush=True)
        if not self._available:
            return

        should_wait = self.blocking if wait is None else wait
        done_event = threading.Event() if should_wait else None
        self._queue.put((clean, done_event))
        if done_event is not None:
            # Bounded wait so TTS can never hang the voice loop indefinitely.
            done_event.wait(timeout=max(5.0, min(30.0, len(clean) * 0.12 + 4.0)))

    def stop(self) -> None:
        """Clear queued speech and interrupt active playback."""
        while True:
            try:
                queued = self._queue.get_nowait()
                if queued is not None and queued[1] is not None:
                    queued[1].set()
            except queue.Empty:
                break
        if self._engine is not None:
            try:
                self._engine.stop()
            except Exception:
                pass
        self._is_speaking.clear()

    def close(self) -> None:
        self.stop()
        if self._thread is not None and self._thread.is_alive():
            self._queue.put(None)
            self._thread.join(timeout=1.5)
