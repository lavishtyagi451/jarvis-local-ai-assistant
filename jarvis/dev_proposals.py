"""Controlled self-improvement proposal generator (read-only; never mutates live code)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ImprovementProposal:
    """Structured developer-mode proposal for a missing capability."""

    requested_task: str
    missing_capability: str
    affected_modules: list[str] = field(default_factory=list)
    approach: str = ""
    suggested_tests: list[str] = field(default_factory=list)

    def format_summary(self) -> str:
        modules = ", ".join(self.affected_modules) if self.affected_modules else "jarvis/actions/"
        tests = "; ".join(self.suggested_tests) if self.suggested_tests else "unit tests for parser and action handler"
        return (
            f"Missing capability: {self.missing_capability}. "
            f"Suggested approach: {self.approach} "
            f"Modules involved: {modules}. "
            f"Recommended tests: {tests}."
        )


def generate_improvement_proposal(user_request: str) -> ImprovementProposal:
    """Analyze a missing capability request and produce a safe developer-mode proposal."""
    lower = user_request.strip().lower()

    if "tab" in lower and ("organize" in lower or "group" in lower or "close" in lower):
        return ImprovementProposal(
            requested_task=user_request,
            missing_capability="Browser tab management (listing, grouping, closing, or organizing tabs)",
            affected_modules=["jarvis/actions/browser_tabs.py", "jarvis/commands/parser.py", "jarvis/actions/router.py", "jarvis/tools.py"],
            approach="Add a browser tab adapter using Chrome DevTools Protocol or browser UI Automation to inspect and organize tabs with confirmation before closing tabs.",
            suggested_tests=["Mock CDP tab list and verify grouping/closing logic", "Verify parser maps tab requests to explicit intents"],
        )

    if any(k in lower for k in ("email", "mail", "gmail", "outlook", "send message", "whatsapp")):
        return ImprovementProposal(
            requested_task=user_request,
            missing_capability="Messaging / email integration with explicit send confirmation",
            affected_modules=["jarvis/actions/messaging.py", "jarvis/commands/confirmation.py", "jarvis/tools.py"],
            approach="Integrate an official API or draft-only flow so Jarvis prepares messages locally and always requires explicit confirmation before sending.",
            suggested_tests=["Ensure consequential policy requires confirmation before send", "Verify draft creation without sending"],
        )

    if any(k in lower for k in ("screenshot", "record screen", "ocr")):
        return ImprovementProposal(
            requested_task=user_request,
            missing_capability="On-demand saved screenshot / advanced OCR workflow",
            affected_modules=["jarvis/screen/observer.py", "jarvis/actions/desktop.py"],
            approach="Add an explicit opt-in screenshot save tool (keeping default observations in memory only) and ensure Tesseract OCR is configured.",
            suggested_tests=["Verify screenshots are never written during routine observe_screen calls", "Verify opt-in save path"],
        )

    return ImprovementProposal(
        requested_task=user_request,
        missing_capability=f"Dedicated handler for '{user_request.strip()[:60]}'",
        affected_modules=["jarvis/commands/models.py", "jarvis/commands/parser.py", "jarvis/actions/router.py", "jarvis/tools.py"],
        approach="Define a typed IntentType and ToolSpec, implement a safe handler with bounded retries and verification, and expose it on a feature branch for review before merging.",
        suggested_tests=["Parser intent recognition test", "Action execution mock test", "Failure and cancellation test"],
    )
