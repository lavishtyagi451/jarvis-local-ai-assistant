"""FastAPI + WebSocket backend powering both the Main Chat App and Floating Mini-Bar."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from jarvis.assistant import AssistantState, JarvisAssistant
from jarvis.llm import LMStudioBrain, OllamaBrain, OpenRouterBrain
from jarvis.responses import sanitize_reply

logger = logging.getLogger("jarvis.ui.server")

STATIC_DIR = Path(__file__).parent / "static"


class CommandPayload(BaseModel):
    text: str
    speak: bool = True


class ModelPayload(BaseModel):
    provider: str  # "openrouter" | "lmstudio" | "ollama" | "offline"


class MicPayload(BaseModel):
    enabled: bool


class JarvisUIHub:
    """Thread-safe state and WebSocket broadcaster wrapping a single JarvisAssistant instance."""

    def __init__(
        self,
        assistant: JarvisAssistant,
        openrouter: OpenRouterBrain | None = None,
        lmstudio: LMStudioBrain | None = None,
        ollama: OllamaBrain | None = None,
        voice_factory=None,  # type: ignore[no-untyped-def]
    ) -> None:
        self.assistant = assistant
        self.openrouter = openrouter
        self.lmstudio = lmstudio
        self.ollama = ollama
        self._voice_factory = voice_factory
        if ollama and ollama.enabled:
            self.active_provider = "ollama"
        elif lmstudio and lmstudio.enabled:
            self.active_provider = "lmstudio"
        elif openrouter and openrouter.enabled:
            self.active_provider = "openrouter"
        else:
            self.active_provider = "offline"
        self.history: list[dict[str, Any]] = []
        self.mic_enabled = False
        self._clients: set[WebSocket] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._command_lock = threading.Lock()
        self._voice_thread: threading.Thread | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def record_message(self, role: str, text: str, status: str = "completed") -> dict[str, Any]:
        clean = sanitize_reply(text, "")
        entry = {
            "role": role,
            "text": clean,
            "status": status,
            "timestamp": time.strftime("%H:%M"),
        }
        if clean:
            self.history.append(entry)
            if len(self.history) > 100:
                self.history = self.history[-100:]
        return entry

    def get_screen_context(self) -> dict[str, Any]:
        obs = self.assistant.context.last_observation
        if obs is None:
            return {"window_title": self.assistant.context.active_window_title or "Desktop", "elements": 0}
        return {"window_title": obs.window_title or "Desktop", "elements": len(obs.elements)}

    def snapshot(self) -> dict[str, Any]:
        return {
            "type": "snapshot",
            "state": self.assistant.state.value,
            "mic_enabled": self.mic_enabled,
            "active_provider": self.active_provider,
            "providers": {
                "openrouter": bool(self.openrouter and self.openrouter.enabled),
                "lmstudio": bool(self.lmstudio and self.lmstudio.is_available()),
                "ollama": bool(self.ollama and self.ollama.is_available()),
            },
            "screen": self.get_screen_context(),
            "history": self.history,
            "preferences": self.assistant.preferences.data if self.assistant.preferences else {},
        }

    def broadcast(self, payload: dict[str, Any]) -> None:
        if self._loop is None or not self._clients:
            return
        asyncio.run_coroutine_threadsafe(self._async_broadcast(payload), self._loop)

    async def _async_broadcast(self, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)

    def set_provider(self, provider: str) -> dict[str, Any]:
        choice = provider.strip().lower()
        if choice == "openrouter" and self.openrouter and self.openrouter.enabled:
            self.assistant.llm_brain = self.openrouter
            self.active_provider = "openrouter"
        elif choice == "lmstudio" and self.lmstudio:
            self.lmstudio.set_enabled(True)
            self.assistant.llm_brain = self.lmstudio
            self.active_provider = "lmstudio"
        elif choice == "ollama" and self.ollama:
            self.ollama._explicitly_enabled = True
            self.assistant.llm_brain = self.ollama
            self.active_provider = "ollama"
        else:
            self.assistant.llm_brain = None
            self.active_provider = "offline"

        self.broadcast({"type": "model_changed", "active_provider": self.active_provider})
        return {"ok": True, "active_provider": self.active_provider}

    def run_command(self, text: str) -> dict[str, Any]:
        clean = text.strip()
        if not clean:
            return {"ok": False, "message": "Please enter a command."}

        user_entry = self.record_message("user", clean)
        self.broadcast({"type": "message", "entry": user_entry})
        self.broadcast({"type": "state", "state": AssistantState.PROCESSING.value})

        with self._command_lock:
            reply = self.assistant.handle_command(clean, interactive_voice=False, confirm=True)

        assistant_entry = self.record_message("assistant", reply.message, status=reply.status.value)
        self.broadcast({"type": "message", "entry": assistant_entry})
        self.broadcast({"type": "screen", "screen": self.get_screen_context()})
        self.broadcast({"type": "state", "state": self.assistant.state.value})
        return {"ok": reply.success, "status": reply.status.value, "message": reply.message}

    def cancel(self) -> None:
        self.assistant.cancel_current_task()
        self.broadcast({"type": "state", "state": AssistantState.IDLE.value})

    def clear_history(self) -> None:
        self.history.clear()
        self.assistant.context.clear()
        self.broadcast({"type": "cleared"})

    def set_mic(self, enabled: bool) -> dict[str, Any]:
        if enabled and (self.assistant.audio_source is None or self.assistant.recognizer is None) and self._voice_factory:
            try:
                audio_source, recognizer = self._voice_factory()
                self.assistant.audio_source = audio_source
                self.assistant.recognizer = recognizer
            except Exception as exc:
                logger.warning("Could not initialize voice pipeline: %s", exc)
                entry = self.record_message("assistant", f"Microphone unavailable: {exc}", status="failed")
                self.broadcast({"type": "message", "entry": entry})
                self.mic_enabled = False
                self.broadcast({"type": "mic", "enabled": False})
                return {"ok": False, "mic_enabled": False, "error": str(exc)}

        self.mic_enabled = enabled
        self.broadcast({"type": "mic", "enabled": self.mic_enabled})
        if enabled and self.assistant.audio_source is not None and self.assistant.recognizer is not None:
            if self._voice_thread is None or not self._voice_thread.is_alive():
                self.assistant.state = AssistantState.LISTENING_FOR_WAKE_WORD
                self._voice_thread = threading.Thread(
                    target=self._run_voice_worker,
                    name="jarvis-ui-voice",
                    daemon=True,
                )
                self._voice_thread.start()
        elif not enabled:
            self.assistant.state = AssistantState.STOPPED
            if self.assistant.audio_source is not None:
                try:
                    self.assistant.audio_source.stop()
                except Exception:
                    pass
        return {"ok": True, "mic_enabled": self.mic_enabled}

    def _run_voice_worker(self) -> None:
        try:
            self.broadcast({"type": "state", "state": AssistantState.LISTENING_FOR_WAKE_WORD.value})
            self.assistant.run_voice_loop()
        except Exception as exc:
            logger.warning("Voice worker stopped: %s", exc)
            entry = self.record_message("assistant", f"Microphone unavailable: {exc}", status="failed")
            self.broadcast({"type": "message", "entry": entry})
        finally:
            self.mic_enabled = False
            self.broadcast({"type": "mic", "enabled": False})
            self.broadcast({"type": "state", "state": AssistantState.IDLE.value})


def create_app(hub: JarvisUIHub) -> FastAPI:
    app = FastAPI(title="Jarvis Local Assistant UI", version="2.0.0")
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.on_event("startup")
    async def _on_startup() -> None:
        hub.bind_loop(asyncio.get_running_loop())

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(str(STATIC_DIR / "index.html"))

    @app.get("/mini")
    async def mini() -> FileResponse:
        return FileResponse(str(STATIC_DIR / "mini.html"))

    @app.get("/api/state")
    async def get_state() -> JSONResponse:
        return JSONResponse(hub.snapshot())

    @app.post("/api/command")
    async def post_command(payload: CommandPayload) -> JSONResponse:
        result = await asyncio.to_thread(hub.run_command, payload.text)
        return JSONResponse(result)

    @app.post("/api/cancel")
    async def post_cancel() -> JSONResponse:
        hub.cancel()
        return JSONResponse({"ok": True})

    @app.post("/api/clear")
    async def post_clear() -> JSONResponse:
        hub.clear_history()
        return JSONResponse({"ok": True})

    @app.post("/api/model")
    async def post_model(payload: ModelPayload) -> JSONResponse:
        return JSONResponse(hub.set_provider(payload.provider))

    @app.post("/api/mic")
    async def post_mic(payload: MicPayload) -> JSONResponse:
        return JSONResponse(hub.set_mic(payload.enabled))

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        await ws.accept()
        hub._clients.add(ws)
        try:
            await ws.send_json(hub.snapshot())
            while True:
                data = await ws.receive_json()
                action = data.get("action")
                if action == "command" and data.get("text"):
                    asyncio.create_task(asyncio.to_thread(hub.run_command, str(data["text"])))
                elif action == "cancel":
                    hub.cancel()
                elif action == "mic":
                    hub.set_mic(bool(data.get("enabled", False)))
        except WebSocketDisconnect:
            hub._clients.discard(ws)
        except Exception:
            hub._clients.discard(ws)

    return app
