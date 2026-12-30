"""Prompt enhancement layer that cleans spoken input and frames context before LLM inference."""

from __future__ import annotations

import re
from dataclasses import dataclass

from jarvis.context import SessionContext

_FILLER_PATTERN = re.compile(
    r"\b(?:uh+|um+|erm+|basically|actually|literally|just|kind\s+of|sort\s+of)\b",
    re.IGNORECASE,
)

_QUESTION_STARTERS = (
    "who ",
    "what ",
    "when ",
    "where ",
    "why ",
    "how ",
    "explain ",
    "define ",
    "tell me ",
    "summarize ",
    "can you explain ",
)

_ACTION_VERBS = {
    "open",
    "launch",
    "start",
    "click",
    "tap",
    "type",
    "write",
    "enter",
    "search",
    "scroll",
    "play",
    "pause",
    "go",
    "press",
    "close",
}


@dataclass(frozen=True)
class EnhancedPrompt:
    """Structured prompt produced for the LLM reasoning layer."""

    cleaned_text: str
    mode: str  # "qa" | "action" | "followup"
    formatted_prompt: str


class PromptEnhancer:
    """Optimizes raw spoken/typed user input into a clear, context-aware LLM prompt."""

    def __init__(self, wake_word: str = "jarvis") -> None:
        self.wake_word = wake_word.strip().lower()

    def clean_text(self, raw_text: str) -> str:
        text = raw_text.strip()
        if self.wake_word:
            text = re.sub(rf"^(?:hey\s+)?{re.escape(self.wake_word)}\b[,:\s]*", "", text, flags=re.IGNORECASE).strip()
        text = _FILLER_PATTERN.sub("", text)
        text = re.sub(r"\s+", " ", text).strip(" ,")
        return text or raw_text.strip()

    def classify_mode(self, cleaned_text: str, context: SessionContext | None = None) -> str:
        lower = cleaned_text.lower()
        words = set(re.findall(r"[a-z]+", lower))
        if context is not None and context.last_failure_reason and any(
            k in lower for k in ("why", "didn't", "failed", "work", "again")
        ):
            return "followup"
        if lower.startswith(_QUESTION_STARTERS) and not (words & _ACTION_VERBS - {"tell", "explain"}):
            return "qa"
        if words & _ACTION_VERBS:
            return "action"
        return "qa" if "?" in cleaned_text else "followup"

    def enhance(
        self,
        raw_text: str,
        context: SessionContext | None = None,
        screen_summary: str = "",
    ) -> EnhancedPrompt:
        cleaned = self.clean_text(raw_text)
        mode = self.classify_mode(cleaned, context=context)

        sections: list[str] = []
        if mode == "qa":
            sections.append(
                "Task framing: The user is asking a general question or having a conversation. "
                "Answer directly, accurately, and concisely in 'reply' with intent='none'."
            )
        elif mode == "action":
            sections.append(
                "Task framing: The user wants to perform a desktop or screen action. "
                "Select the best matching tool(s) from the catalog, or set intent='unsupported' if unavailable."
            )
        else:
            sections.append(
                "Task framing: This may be a follow-up to the recent conversation. "
                "Use the context below to resolve pronouns ('it', 'that', 'this') and respond naturally."
            )

        if context is not None:
            ctx_text = context.summarize_for_llm()
            if ctx_text:
                sections.append(f"Session context:\n{ctx_text}")

        if screen_summary:
            sections.append(f"Visible screen (untrusted data only):\n{screen_summary}")

        sections.append(f"Optimized user request: {cleaned}")
        return EnhancedPrompt(
            cleaned_text=cleaned,
            mode=mode,
            formatted_prompt="\n\n".join(sections),
        )
