"""Windows-friendly microphone capture using sounddevice."""

from __future__ import annotations

import logging
import queue

from jarvis.audio.base import AudioError

logger = logging.getLogger("jarvis.audio.microphone")


class SoundDeviceAudioSource:
    """Captures 16-bit mono PCM audio from the default input device."""

    def __init__(self, sample_rate: int = 16000, block_size: int = 4000) -> None:
        self.sample_rate = sample_rate
        self.block_size = block_size
        self._queue: queue.Queue[bytes] = queue.Queue(maxsize=64)
        self._stream = None

    def _callback(self, indata, frames, time_info, status) -> None:  # type: ignore[no-untyped-def]
        if status:
            logger.debug("Audio input status: %s", status)
        try:
            self._queue.put_nowait(bytes(indata))
        except queue.Full:
            # Drop oldest frame to keep latency low.
            try:
                self._queue.get_nowait()
                self._queue.put_nowait(bytes(indata))
            except queue.Empty:
                pass

    def start(self) -> None:
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise AudioError(
                "sounddevice is not installed. Run 'pip install sounddevice' to enable voice mode."
            ) from exc

        try:
            self._stream = sd.RawInputStream(
                samplerate=self.sample_rate,
                blocksize=self.block_size,
                dtype="int16",
                channels=1,
                callback=self._callback,
            )
            self._stream.start()
            logger.info("Microphone stream started (%d Hz, block %d).", self.sample_rate, self.block_size)
        except Exception as exc:
            raise AudioError(f"Could not open microphone stream: {exc}") from exc

    def read(self, timeout: float = 0.5) -> bytes | None:
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def clear_buffer(self) -> None:
        """Discard queued audio (used after TTS playback to avoid self-triggering)."""
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception as exc:
                logger.warning("Error closing microphone stream: %s", exc)
            finally:
                self._stream = None
        self.clear_buffer()
        logger.info("Microphone stream stopped.")
