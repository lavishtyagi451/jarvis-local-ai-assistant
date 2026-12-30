"""Optional free LLM brain integration via OpenRouter (stdlib HTTP, no extra deps)."""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

from jarvis.commands.models import IntentType, ParsedCommand

logger = logging.getLogger("jarvis.llm")

ALLOWED_INTENTS = {
    IntentType.OPEN_APP.value,
    IntentType.OPEN_FOLDER.value,
    IntentType.OPEN_WEBSITE.value,
    IntentType.WEB_SEARCH.value,
    IntentType.YOUTUBE_SEARCH.value,
    IntentType.GET_TIME.value,
    IntentType.GET_DATE.value,
    IntentType.STOP_LISTENING.value,
}

SYSTEM_PROMPT = """You are Jarvis, a concise, polite personal desktop assistant.
Reply ONLY with valid JSON (no markdown fences) in this exact format:
{
  "reply": "Short spoken response (1-2 sentences max).",
  "intent": "none" | "open_app" | "open_folder" | "open_website" | "web_search" | "youtube_search" | "get_time" | "get_date" | "stop_listening",
  "target": "argument string for the intent, or empty string"
}
Rules:
- If the user is asking a general question or chatting, set intent to "none" and answer concisely in "reply".
- If the user wants a desktop action, map it to one of the allowed intents and set "target".
- Never output shell commands.
"""


@dataclass(frozen=True)
class LLMResponse:
    """Structured result from the optional LLM brain."""

    reply: str
    command: ParsedCommand | None = None


class OpenRouterBrain:
    """Calls OpenRouter's free chat completions API when OPENROUTER_API_KEY is configured."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str = "meta-llama/llama-3.3-70b-instruct:free",
        base_url: str = "https://openrouter.ai/api/v1/chat/completions",
        timeout_seconds: float = 15.0,
    ) -> None:
        self.api_key = (api_key or os.environ.get("OPENROUTER_API_KEY") or "").strip()
        self.model = model
        self.base_url = base_url
        self.timeout_seconds = timeout_seconds

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def ask(self, user_text: str) -> LLMResponse | None:
        """Query OpenRouter and parse a structured reply + optional safe command."""
        if not self.enabled:
            return None

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_text},
            ],
            "temperature": 0.2,
            "max_tokens": 200,
        }
        request = urllib.request.Request(
            self.base_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://github.com/lavishtyagi451/jarvis-local-ai-assistant",
                "X-Title": "Jarvis Local Assistant",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                body = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            logger.warning("OpenRouter request failed: %s", exc)
            return None

        try:
            content = str(body["choices"][0]["message"]["content"]).strip()
        except (KeyError, IndexError, TypeError):
            logger.warning("Unexpected OpenRouter response payload: %s", body)
            return None

        return _parse_llm_content(content, user_text)


def _parse_llm_content(content: str, raw_text: str) -> LLMResponse:
    """Safely parse JSON from the LLM, falling back to plain-text conversational reply."""
    cleaned = content.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`").removeprefix("json").strip()

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        return LLMResponse(reply=cleaned or "I heard you, sir, but I couldn't form a response.")

    if not isinstance(data, dict):
        return LLMResponse(reply=cleaned)

    reply = str(data.get("reply", "")).strip() or "Done, sir."
    intent_name = str(data.get("intent", "none")).strip().lower()
    target = str(data.get("target", "")).strip()

    if intent_name in ALLOWED_INTENTS:
        cmd = ParsedCommand(
            intent=IntentType(intent_name),
            raw_text=raw_text,
            normalized_text=raw_text.strip().lower(),
            target=target,
        )
        return LLMResponse(reply=reply, command=cmd)

    return LLMResponse(reply=reply, command=None)
