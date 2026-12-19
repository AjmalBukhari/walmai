"""`walmai serve` - the WalmAI API server.

WalmAI runs as an independent local-first assistant server:
1. First run without an AI name -> interactive name setup.
2. Loads WalmAI config and resolves the configured inference engine.
3. Builds a FastAPI app with OpenAI-compatible chat/model endpoints.
4. Mounts WalmAI routers (branding, voice, automation, vision, browser, updates).
5. Auto-picks a free port when the default is busy.
"""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse


def _port_open(port: int, host: str = "127.0.0.1") -> bool:
    try:
        with socket.create_connection((host, port), 0.4):
            return True
    except OSError:
        return False


def frontend_dist() -> Path | None:
    """Directory holding the built HUD (``frontend/dist``), or None."""
    if getattr(sys, "frozen", False):
        bases = [Path(getattr(sys, "_MEIPASS", ""))] if getattr(sys, "_MEIPASS", None) else []
        bases.append(Path(sys.executable).resolve().parent)
        for base in bases:
            for cand in (base / "frontend" / "dist", base / "_internal" / "frontend" / "dist"):
                if (cand / "index.html").is_file():
                    return cand
        return None
    root = Path(__file__).resolve().parents[2]
    cand = root / "frontend" / "dist"
    return cand if (cand / "index.html").is_file() else None


def mount_frontend(app) -> bool:
    """Serve the built HUD from the API server itself (production / frozen)."""
    dist = frontend_dist()
    if dist is None:
        return False
    try:
        from fastapi.staticfiles import StaticFiles

        app.mount("/", StaticFiles(directory=str(dist), html=True), name="walmai-hud")
        return True
    except Exception:
        return False


def _find_free_port(first: int, host: str = "127.0.0.1") -> int:
    for port in range(first, first + 50):
        if not _port_open(port, host):
            return port
    return first


def _state_file() -> Path:
    from walmai.config import state_dir

    return state_dir() / "server.json"


def _pid_file() -> Path:
    from walmai.config import state_dir

    return state_dir() / "server.pid"


def _record_state(host: str, port: int) -> None:
    state = {
        "pid": os.getpid(),
        "host": host,
        "port": port,
        "started": time.time(),
        "ai_name": None,
    }
    try:
        from walmai import branding

        state["ai_name"] = branding.get_name()
    except Exception:
        pass
    p = _state_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state), encoding="utf-8")
    os.replace(tmp, p)
    try:
        _pid_file().write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass


def read_state() -> dict | None:
    """Read the WalmAI server state file (for ``walmai status``)."""
    try:
        return json.loads(_state_file().read_text(encoding="utf-8"))
    except Exception:
        return None


def _is_walmai(port: int) -> bool:
    try:
        import httpx

        r = httpx.get(f"http://127.0.0.1:{port}/v1/walmai/info", timeout=2)
        return r.status_code == 200 and "walmai" in r.text
    except Exception:
        return False


def _sse(data: dict[str, Any]) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


def _chat_stream(app: FastAPI, payload: dict[str, Any]):
    from walmai import branding

    engine = getattr(app.state, "engine", None)
    model = payload.get("model") or getattr(app.state, "model", "")
    messages = payload.get("messages") or []
    if not isinstance(messages, list):
        messages = []
    # Ensure persona is present unless caller already supplied a system message.
    has_system = any(isinstance(m, dict) and m.get("role") == "system" for m in messages)
    if not has_system:
        messages = [{"role": "system", "content": branding.persona_system_prompt()}] + messages

    temperature = float(payload.get("temperature", 0.7))
    max_tokens = int(payload.get("max_tokens", 2048))
    created = int(time.time())
    chunk_id = f"chatcmpl-walmai-{created}"

    def _role_chunk() -> dict[str, Any]:
        return {
            "id": chunk_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model,
            "choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}],
        }

    def _text_chunk(text: str) -> dict[str, Any]:
        return {
            "id": chunk_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model,
            "choices": [{"index": 0, "delta": {"content": text}, "finish_reason": None}],
        }

    def _done_chunk() -> dict[str, Any]:
        return {
            "id": chunk_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model,
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
        }

    yield _sse(_role_chunk())

    try:
        stream = getattr(engine, "stream_chat", None)
        if callable(stream):
            emitted = False
            for chunk in stream(messages, model=model, temperature=temperature, max_tokens=max_tokens):
                try:
                    delta = chunk["choices"][0].get("delta", {})
                    text = delta.get("content")
                except Exception:
                    text = None
                if text:
                    emitted = True
                    yield _sse(_text_chunk(str(text)))
            if not emitted:
                # fallback to non-streaming
                result = engine.generate(messages, model=model, temperature=temperature, max_tokens=max_tokens)
                content = getattr(result, "content", None) or (result.get("content") if isinstance(result, dict) else "")
                if content:
                    yield _sse(_text_chunk(str(content)))
        else:
            result = engine.generate(messages, model=model, temperature=temperature, max_tokens=max_tokens)
            content = getattr(result, "content", None) or (result.get("content") if isinstance(result, dict) else "")
            if content:
                yield _sse(_text_chunk(str(content)))
    except Exception as exc:
        yield _sse(_text_chunk(f"\n\n[WalmAI error: {exc}]"))
    yield _sse(_done_chunk())
    yield "data: [DONE]\n\n"


def create_app(engine: Any, model_name: str, engine_name: str) -> FastAPI:
    from walmai import __version__, branding
    from walmai.config import load_config

    app = FastAPI(title="WalmAI", version=__version__)
    app.state.engine = engine
    app.state.model = model_name
    app.state.engine_name = engine_name
    app.state.bus = None
    app.state.session_start = time.time()

    # CORS for local UI/dev/mobile webviews.
    from fastapi.middleware.cors import CORSMiddleware

    origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "https://localhost",
        "http://localhost",
        "capacitor://localhost",
        "ionic://localhost",
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "name": branding.get_name(),
            "engine": getattr(app.state, "engine_name", ""),
            "model": getattr(app.state, "model", ""),
            "engine_connected": getattr(app.state, "engine", None) is not None,
        }

    @app.get("/v1/models")
    def list_models() -> dict[str, Any]:
        eng = getattr(app.state, "engine", None)
        models: list[str] = []
        if eng is not None:
            try:
                models = eng.list_models() or []
            except Exception:
                models = []
        current = getattr(app.state, "model", "")
        if current and current not in models:
            models.insert(0, current)
        if not models and current:
            models = [current]
        return {
            "object": "list",
            "data": [
                {"id": m, "object": "model", "owned_by": getattr(app.state, "engine_name", "walmai")}
                for m in models
            ],
        }

    @app.get("/v1/recommended-model")
    def recommended_model() -> dict[str, Any]:
        m = getattr(app.state, "model", "") or ""
        return {"model": m, "reason": "Configured WalmAI model" if m else "No model configured"}

    @app.get("/v1/savings")
    def savings() -> dict[str, Any]:
        # Local-only simple accounting placeholder (independent mode).
        return {
            "total_requests": 0,
            "total_tokens": 0,
            "total_cost_usd": 0,
            "local_requests": 0,
            "cloud_requests": 0,
            "estimated_savings_usd": 0,
            "session_start": getattr(app.state, "session_start", time.time()),
            "engine": getattr(app.state, "engine_name", ""),
            "model": getattr(app.state, "model", ""),
        }

    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request):
        if getattr(request.app.state, "engine", None) is None:
            return JSONResponse(status_code=503, content={"detail": "No inference engine is connected."})
        payload = await request.json()
        stream = bool(payload.get("stream", True))
        if stream:
            return StreamingResponse(_chat_stream(request.app, payload), media_type="text/event-stream")
        # non-streaming
        from walmai import branding

        messages = payload.get("messages") or []
        if not isinstance(messages, list):
            messages = []
        has_system = any(isinstance(m, dict) and m.get("role") == "system" for m in messages)
        if not has_system:
            messages = [{"role": "system", "content": branding.persona_system_prompt()}] + messages
        model = payload.get("model") or getattr(request.app.state, "model", "")
        result = request.app.state.engine.generate(
            messages,
            model=model,
            temperature=float(payload.get("temperature", 0.7)),
            max_tokens=int(payload.get("max_tokens", 2048)),
        )
        content = getattr(result, "content", None) or (result.get("content") if isinstance(result, dict) else str(result))
        return {
            "id": f"chatcmpl-walmai-{int(time.time())}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": model,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
        }

    # Mount WalmAI routers.
    from walmai.server_routes import router as walmai_router
    app.include_router(walmai_router)
    try:
        from walmai.automation_routes import router as automation_router
        app.include_router(automation_router)
    except Exception:
        pass
    try:
        from walmai.update_routes import router as update_router
        app.include_router(update_router)
    except Exception:
        pass
    try:
        from walmai.vision_routes import router as vision_router
        app.include_router(vision_router)
    except Exception:
        pass
    try:
        from walmai.browser_routes import router as browser_router
        app.include_router(browser_router)
    except Exception:
        pass

    # Optional voice bridge / skill injection (best-effort).
    try:
        from walmai.speech_bridge import wire as _wire_speech
        _wire_speech(app)
    except Exception:
        pass
    try:
        from walmai.skill_middleware import SkillInjectionMiddleware
        app.add_middleware(SkillInjectionMiddleware)
    except Exception:
        pass

    # Engine-disconnected guard.
    from walmai.engine_resolve import add_disconnected_guard
    add_disconnected_guard(app)

    # Keep config load side effect available (ensures ~/.walmai exists).
    try:
        load_config()
    except Exception:
        pass
    return app


def serve(host: str | None = None, port: int | None = None, *, log_level: str = "info") -> None:
    """Build and run the WalmAI API server (blocks)."""
    from rich.console import Console

    from walmai import branding
    from walmai.config import load_config as walmai_load

    console = Console(stderr=True)
    wcfg = walmai_load()

    # ---- 1. First-run name setup ----------------------------------------
    if not branding.is_setup():
        from walmai import namesetup

        if sys.stdin is not None and sys.stdin.isatty():
            namesetup.run_setup_cli(console)
        else:
            namesetup.setup_from_env()
            if not branding.is_setup():
                console.print(
                    "[yellow]No AI name set yet - using the default 'WalmAI'. "
                    "To pick a name: walmai name \"<name>\"[/yellow]"
                )

    # ---- 2. Resolve engine ----------------------------------------------
    from walmai.engine_resolve import build_engine, start_engine_watchdog

    resolved = build_engine(wcfg, None)
    if resolved is None:
        console.print(
            "[yellow bold]No reachable inference engine at boot - starting disconnected.[/yellow bold]\n"
            "  The app still opens. Configure a provider in Settings > Models & Keys,\n"
            "  or wait - the server re-checks and applies automatically."
        )
        engine_name, engine, model_name = "", None, (wcfg.inference.model or "").strip()
    else:
        engine_name, engine, model_name = resolved

    # ---- 3. Build app ---------------------------------------------------
    app = create_app(engine, model_name, engine_name)

    # Automation scheduler (best-effort).
    try:
        from walmai import automation
        automation.init(engine, model_name)
        automation.start_scheduler()
    except Exception:
        pass

    # ---- 4. Ports -------------------------------------------------------
    bind_host = host or wcfg.server.host or "127.0.0.1"
    bind_port = port if port is not None else wcfg.server.port
    if _port_open(bind_port, bind_host) and not _is_walmai(bind_port):
        chosen = _find_free_port(bind_port, bind_host)
        console.print(f"[yellow]Port {bind_port} is in use - WalmAI API running on {chosen}.[/yellow]")
        bind_port = chosen

    _record_state(bind_host, bind_port)

    # Conversation loop wiring.
    try:
        from walmai import conversation as _conversation
        _conversation.attach_server(bind_port)
    except Exception:
        pass

    console.print(
        f"[green bold]WalmAI API server[/green bold] - [bold]{branding.get_name()}[/bold]\n"
        f"  Engine: [cyan]{engine_name or 'disconnected'}[/cyan]\n"
        f"  Model:  [cyan]{model_name or '(none)'}[/cyan]\n"
        f"  URL:    [cyan]http://{bind_host}:{bind_port}[/cyan]\n"
        f"  API:    [cyan]/v1/chat/completions[/cyan] | [cyan]/v1/walmai/branding[/cyan]"
    )

    # Background warmups.
    try:
        from walmai import voice as _voice
        threading.Thread(target=_voice.prewarm, daemon=True, name="voice-prewarm").start()
    except Exception:
        pass
    try:
        from walmai import automation as _automation
        threading.Thread(target=_automation.prewarm_skill_index, daemon=True, name="skill-index-prewarm").start()
    except Exception:
        pass

    if engine is None:
        start_engine_watchdog(app, wcfg.inference, None, lambda msg: console.print(f"[green]{msg}[/green]"))

    if mount_frontend(app):
        console.print("[dim]Serving built HUD from this server.[/dim]")

    try:
        import uvicorn

        uvicorn.run(app, host=bind_host, port=bind_port, log_level=log_level)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            _state_file().unlink(missing_ok=True)
            _pid_file().unlink(missing_ok=True)
        except OSError:
            pass


if __name__ == "__main__":
    serve()
