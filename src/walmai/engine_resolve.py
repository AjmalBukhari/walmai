"""Native engine resolution for WalmAI.

WalmAI is fully independent: this module builds an OpenAI-compatible engine
from WalmAI config (provider/base URL/API key/model) with no external brain
framework dependency.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any

from walmai.engine import DEFAULT_BASE_URLS, WalmAIEngine

DISCONNECTED_CHAT_MSG = (
    "WalmAI booted without a reachable inference engine. "
    "Open Settings > Models & Keys and Save & apply a reachable provider, "
    "or wait: the server re-checks every 20 seconds and applies it when available."
)

_CLOUD_ENV_KEYS = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}


def _normalize_base_url(provider: str, base_url: str) -> str:
    base = (base_url or "").strip().rstrip("/")
    if base:
        # Common convenience: user gives host root, not /v1.
        if not base.endswith("/v1") and not base.endswith("/api"):
            # keep as-is for custom endpoints that already include path; heuristic only
            if provider in {"ollama", "llamacpp", "vllm", "lmstudio", "openai", "openrouter", "custom", ""}:
                base = base + "/v1"
        return base
    return DEFAULT_BASE_URLS.get(provider, DEFAULT_BASE_URLS["ollama"])


def _pick_api_key(provider: str, explicit: str) -> str:
    if explicit:
        return explicit.strip()
    env_name = _CLOUD_ENV_KEYS.get(provider)
    if env_name:
        return os.environ.get(env_name, "").strip()
    # local engines often don't need a key
    return os.environ.get("WALMAI_API_KEY", "").strip()


def build_engine(wcfg: Any, _oj_config: Any = None) -> tuple[str, Any, str] | None:
    """Resolve and construct ``(engine_name, engine, model)`` from WalmAI config."""
    inference = getattr(wcfg, "inference", None)
    provider = ((getattr(inference, "provider", "") or "").strip().lower()) if inference else ""
    model = ((getattr(inference, "model", "") or "").strip()) if inference else ""
    base_url = ((getattr(inference, "base_url", "") or "").strip()) if inference else ""
    api_key = ((getattr(inference, "api_key", "") or "").strip()) if inference else ""

    # Back-compat with older WalmAI config fields.
    if not base_url and inference and getattr(inference, "llamacpp_host", ""):
        base_url = str(getattr(inference, "llamacpp_host"))
        provider = provider or "llamacpp"
    if not api_key and inference and getattr(inference, "llamacpp_api_key", ""):
        api_key = str(getattr(inference, "llamacpp_api_key"))

    provider = provider or "ollama"
    base_url = _normalize_base_url(provider, base_url)
    api_key = _pick_api_key(provider, api_key)

    engine = WalmAIEngine(provider=provider, base_url=base_url, api_key=api_key, model=model)
    if not engine.health_check():
        # Keep explicit config but report unavailable.
        # For cloud providers without key, treat as unavailable.
        if provider in _CLOUD_ENV_KEYS and not api_key:
            return None
        # For local providers, also unavailable when not reachable.
        # But if user explicitly set a model/base_url we still allow returning engine
        # only when a health signal exists; otherwise None.
        # Try one more lenient check: if base_url was explicitly set, allow it.
        if not base_url:
            return None
        # explicit config: allow engine object so UI can show actionable errors later
        # but only when the endpoint at least responds.
        try:
            import httpx

            with httpx.Client(timeout=3) as client:
                r = client.get(base_url, headers=engine._headers())
            if r.status_code >= 500:
                return None
        except Exception:
            return None

    resolved_model = model
    if not resolved_model:
        models = engine.list_models()
        if models:
            resolved_model = models[0]
    resolved_model = resolved_model or provider
    engine.model = resolved_model
    return provider, engine, resolved_model


def apply_engine_to_app(app: Any, engine_name: str, engine: Any, model: str) -> dict:
    """Hot-swap a freshly built engine into a running WalmAI app."""
    app.state.engine = engine
    app.state.model = model
    app.state.engine_name = engine_name

    from walmai import automation

    try:
        automation.init(engine, model)
    except Exception:
        pass

    try:
        from walmai import mcp_cmd

        mcp_cmd._ENGINE_CACHE.clear()
    except Exception:
        pass

    return {"engine": engine_name, "model": model}


def add_disconnected_guard(app: Any) -> None:
    from fastapi.responses import JSONResponse

    @app.middleware("http")
    async def _disconnected_guard(request, call_next):
        path = request.url.path
        chat_path = path.startswith("/v1/chat") or path == "/v1/completions"
        if chat_path and getattr(app.state, "engine", None) is None:
            return JSONResponse(status_code=503, content={"detail": DISCONNECTED_CHAT_MSG})
        return await call_next(request)


def watchdog_step(app: Any, _interval_cfg: Any, _oj_config: Any, log: Any) -> bool:
    if getattr(app.state, "engine", None) is not None:
        return True
    try:
        from walmai import config as wconfig

        wcfg = wconfig.load_config()
        resolved = build_engine(wcfg, None)
    except Exception:
        return False
    if resolved is None:
        return False
    engine_name, engine, model = resolved
    try:
        apply_engine_to_app(app, engine_name, engine, model)
    except Exception:
        return False
    log(f"provider '{engine_name}' is available - engine applied, chat is live")
    return True


def start_engine_watchdog(
    app: Any, interval_cfg: Any, oj_config: Any, log: Any, interval: float = 20.0
) -> threading.Thread:
    def _loop() -> None:
        while True:
            try:
                if watchdog_step(app, interval_cfg, oj_config, log):
                    return
            except Exception:
                pass
            time.sleep(interval)

    t = threading.Thread(target=_loop, daemon=True, name="engine-watchdog")
    t.start()
    return t
