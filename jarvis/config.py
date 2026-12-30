"""Configuration loading and defaults for Jarvis Local Assistant."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_APPS: dict[str, list[str]] = {
    "chrome": ["chrome.exe"],
    "google chrome": ["chrome.exe"],
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "calc": ["calc.exe"],
    "vs code": ["code.cmd"],
    "vscode": ["code.cmd"],
    "visual studio code": ["code.cmd"],
    "explorer": ["explorer.exe"],
    "file explorer": ["explorer.exe"],
}

DEFAULT_WEBSITES: dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "github": "https://github.com",
}


class ConfigError(ValueError):
    """Raised when configuration file cannot be parsed or validated."""


@dataclass
class AssistantConfig:
    """Typed runtime configuration for the assistant."""

    assistant_name: str = "Jarvis"
    wake_word: str = "jarvis"
    mode: str = "text"
    sample_rate: int = 16000
    block_size: int = 4000
    command_timeout_seconds: float = 8.0
    awake_timeout_seconds: float = 240.0
    post_speech_cooldown_seconds: float = 0.45
    confirm_commands: bool = False
    confirm_consequential: bool = True
    vosk_model_path: str = "models/vosk-model-en-us-0.22-lgraph"
    whisper_model_size: str = "base.en"
    tts_rate: int = 190
    tts_volume: float = 1.0
    openrouter_model: str = "google/gemini-2.0-flash-exp:free"
    ollama_enabled: bool = False
    ollama_model: str = "qwen2.5:3b"
    developer_mode: bool = False
    learned_commands_path: str = "learned_commands.json"
    preferences_path: str = "preferences.json"
    capabilities_path: str = "capabilities.json"
    search_engine_url: str = "https://www.google.com/search?q={query}"
    youtube_search_url: str = "https://www.youtube.com/results?search_query={query}"
    log_file: str = "logs/jarvis.log"
    log_level: str = "INFO"
    apps: dict[str, list[str]] = field(default_factory=lambda: dict(DEFAULT_APPS))
    websites: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_WEBSITES))

    def validate(self) -> None:
        """Validate critical configuration fields."""
        if not self.wake_word.strip():
            raise ConfigError("wake_word must not be empty.")
        if self.mode not in {"text", "voice"}:
            raise ConfigError("mode must be either 'text' or 'voice'.")
        if self.sample_rate <= 0 or self.block_size <= 0:
            raise ConfigError("sample_rate and block_size must be positive integers.")
        if self.command_timeout_seconds <= 0 or self.awake_timeout_seconds <= 0:
            raise ConfigError("command_timeout_seconds and awake_timeout_seconds must be greater than zero.")
        if not (0.0 <= self.tts_volume <= 1.0):
            raise ConfigError("tts_volume must be between 0.0 and 1.0.")


def _normalize_apps(raw_apps: Any) -> dict[str, list[str]]:
    merged = {k.lower(): list(v) for k, v in DEFAULT_APPS.items()}
    if raw_apps is None:
        return merged
    if not isinstance(raw_apps, dict):
        raise ConfigError("'apps' must be a JSON object mapping app names to command lists or strings.")
    for name, command in raw_apps.items():
        key = str(name).strip().lower()
        if isinstance(command, str) and command.strip():
            merged[key] = [command.strip()]
        elif isinstance(command, list) and command and all(isinstance(part, str) and part.strip() for part in command):
            merged[key] = [part.strip() for part in command]
        else:
            raise ConfigError(f"Invalid command entry for app '{name}'. Use a path string or list of strings.")
    return merged


def _normalize_websites(raw_websites: Any) -> dict[str, str]:
    merged = {k.lower(): v for k, v in DEFAULT_WEBSITES.items()}
    if raw_websites is None:
        return merged
    if not isinstance(raw_websites, dict):
        raise ConfigError("'websites' must be a JSON object mapping site names to URLs.")
    for name, url in raw_websites.items():
        if not isinstance(url, str) or not url.strip():
            raise ConfigError(f"Invalid URL for website '{name}'.")
        merged[str(name).strip().lower()] = url.strip()
    return merged


def load_config(config_path: str | Path | None = None) -> AssistantConfig:
    """Load configuration from JSON if present, otherwise return defaults."""
    if config_path is None:
        default_path = Path("config.json")
        if default_path.exists():
            config_path = default_path
        else:
            return AssistantConfig()

    path = Path(config_path)
    if not path.exists():
        raise ConfigError(f"Configuration file not found: {path}")

    try:
        raw_data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in configuration file {path}: {exc}") from exc

    if not isinstance(raw_data, dict):
        raise ConfigError("Configuration root must be a JSON object.")

    config = AssistantConfig(
        assistant_name=str(raw_data.get("assistant_name", "Jarvis")),
        wake_word=str(raw_data.get("wake_word", "jarvis")).strip().lower(),
        mode=str(raw_data.get("mode", "text")).strip().lower(),
        sample_rate=int(raw_data.get("sample_rate", 16000)),
        block_size=int(raw_data.get("block_size", 4000)),
        command_timeout_seconds=float(raw_data.get("command_timeout_seconds", 8.0)),
        awake_timeout_seconds=float(raw_data.get("awake_timeout_seconds", 240.0)),
        post_speech_cooldown_seconds=float(raw_data.get("post_speech_cooldown_seconds", 0.45)),
        confirm_commands=bool(raw_data.get("confirm_commands", False)),
        confirm_consequential=bool(raw_data.get("confirm_consequential", True)),
        vosk_model_path=str(raw_data.get("vosk_model_path", "models/vosk-model-en-us-0.22-lgraph")),
        whisper_model_size=str(raw_data.get("whisper_model_size", "base.en")),
        tts_rate=int(raw_data.get("tts_rate", 190)),
        tts_volume=float(raw_data.get("tts_volume", 1.0)),
        openrouter_model=str(raw_data.get("openrouter_model", "google/gemini-2.0-flash-exp:free")),
        ollama_enabled=bool(raw_data.get("ollama_enabled", False)),
        ollama_model=str(raw_data.get("ollama_model", "qwen2.5:3b")),
        developer_mode=bool(raw_data.get("developer_mode", False)),
        learned_commands_path=str(raw_data.get("learned_commands_path", "learned_commands.json")),
        preferences_path=str(raw_data.get("preferences_path", "preferences.json")),
        capabilities_path=str(raw_data.get("capabilities_path", "capabilities.json")),
        search_engine_url=str(raw_data.get("search_engine_url", "https://www.google.com/search?q={query}")),
        youtube_search_url=str(raw_data.get("youtube_search_url", "https://www.youtube.com/results?search_query={query}")),
        log_file=str(raw_data.get("log_file", "logs/jarvis.log")),
        log_level=str(raw_data.get("log_level", "INFO")).upper(),
        apps=_normalize_apps(raw_data.get("apps")),
        websites=_normalize_websites(raw_data.get("websites")),
    )
    config.validate()
    return config
