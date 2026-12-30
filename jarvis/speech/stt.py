"""Offline speech-to-text implementation backed by Vosk."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from jarvis.speech.base import SpeechError

logger = logging.getLogger("jarvis.speech.stt")


class VoskSpeechRecognizer:
    """Offline streaming speech recognizer using Vosk."""

    def __init__(self, model_path: str | Path, sample_rate: int = 16000) -> None:
        self.model_path = Path(model_path)
        self.sample_rate = sample_rate

        if not self.model_path.exists():
            raise SpeechError(
                f"Vosk model not found at '{self.model_path}'. "
                "Download a model (e.g. vosk-model-small-en-us-0.15) from "
                "https://alphacephei.com/vosk/models and extract it to the models/ folder."
            )

        try:
            from vosk import KaldiRecognizer, Model, SetLogLevel
        except ImportError as exc:
            raise SpeechError(
                "vosk is not installed. Run 'pip install vosk' to enable offline speech recognition."
            ) from exc

        SetLogLevel(-1)
        try:
            self._model = Model(str(self.model_path))
            self._recognizer = KaldiRecognizer(self._model, float(self.sample_rate))
            logger.info("Loaded Vosk model from %s", self.model_path)
        except Exception as exc:
            raise SpeechError(f"Failed to load Vosk model from '{self.model_path}': {exc}") from exc

    def accept_audio(self, pcm_bytes: bytes) -> str | None:
        """Feed PCM audio bytes and return a final transcript when an utterance ends."""
        if self._recognizer.AcceptWaveform(pcm_bytes):
            payload = json.loads(self._recognizer.Result())
            text = str(payload.get("text", "")).strip()
            return text or None
        return None

    def partial_result(self) -> str:
        """Return the current partial recognition hypothesis."""
        payload = json.loads(self._recognizer.PartialResult())
        return str(payload.get("partial", "")).strip()

    def reset(self) -> None:
        """Clear recognizer state between listening turns."""
        self._recognizer.Reset()


class HybridWhisperVoskRecognizer:
    """Uses Vosk for fast utterance endpointing and faster-whisper for high-accuracy transcription."""

    def __init__(
        self,
        vosk_model_path: str | Path,
        whisper_model_size: str = "base.en",
        sample_rate: int = 16000,
        fast_wake_words: set[str] | None = None,
        cpu_threads: int = 4,
    ) -> None:
        self._vosk = VoskSpeechRecognizer(vosk_model_path, sample_rate=sample_rate)
        self.sample_rate = sample_rate
        self.fast_wake_words = {w.strip().lower() for w in (fast_wake_words or {"jarvis", "hey jarvis"})}
        self._buffer = bytearray()

        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise SpeechError("faster-whisper is not installed.") from exc

        try:
            self._whisper = WhisperModel(
                whisper_model_size,
                device="cpu",
                compute_type="int8",
                cpu_threads=cpu_threads,
            )
            logger.info(
                "Loaded faster-whisper model '%s' on CPU (int8, threads=%d).",
                whisper_model_size,
                cpu_threads,
            )
        except Exception as exc:
            raise SpeechError(f"Failed to load faster-whisper model '{whisper_model_size}': {exc}") from exc

    def accept_audio(self, pcm_bytes: bytes) -> str | None:
        self._buffer.extend(pcm_bytes)
        vosk_text = self._vosk.accept_audio(pcm_bytes)
        if vosk_text is None:
            return None

        audio_bytes = bytes(self._buffer)
        self._buffer.clear()

        # Fast path: skip Whisper when Vosk already captured a clean bare wake word or tiny audio.
        normalized_vosk = vosk_text.strip().lower().strip(".,!? ")
        if normalized_vosk in self.fast_wake_words or len(audio_bytes) < int(self.sample_rate * 2 * 0.25):
            return vosk_text

        try:
            import numpy as np

            audio_np = np.frombuffer(audio_bytes, dtype=np.int16).astype(np.float32) / 32768.0
            # Vosk already performed endpointing, so vad_filter=False avoids redundant ONNX Silero VAD latency.
            segments, _ = self._whisper.transcribe(
                audio_np,
                language="en",
                beam_size=1,
                vad_filter=False,
                without_timestamps=True,
                condition_on_previous_text=False,
            )
            text = " ".join(seg.text.strip() for seg in segments).strip()
            return text or vosk_text
        except Exception as exc:
            logger.warning("Whisper transcription failed (%s); falling back to Vosk text.", exc)
            return vosk_text

    def partial_result(self) -> str:
        return self._vosk.partial_result()

    def reset(self) -> None:
        self._buffer.clear()
        self._vosk.reset()
