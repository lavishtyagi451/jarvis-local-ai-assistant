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
