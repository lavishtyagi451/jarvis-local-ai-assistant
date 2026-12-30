"""Audio source interface for interchangeable microphone capture."""

from __future__ import annotations

from typing import Protocol


class AudioError(RuntimeError):
    """Raised when an audio input device cannot be opened or read."""


class AudioSource(Protocol):
    """Protocol for streaming raw 16-bit mono PCM audio frames."""

    def start(self) -> None: ...

    def read(self, timeout: float = 0.5) -> bytes | None: ...

    def clear_buffer(self) -> None: ...

    def stop(self) -> None: ...
