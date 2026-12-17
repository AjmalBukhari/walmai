"""Shared engine resolution — server startup AND live provider switching.

``build_engine`` replicates the startup resolution (serve_cmd step 3): the
WalmAI inference config is authoritative, cloud selections map onto the
OpenJarvis "cloud" engine, and a user-entered base URL is mirrored into the
OpenJarvis config so the engine constructor sees it. ``get_engine`` health
checks the result and never silently substitutes for an explicit choice, so
an unavailable provider returns ``None`` — callers report that honestly.

``apply_engine_to_app`` hot-swaps a freshly built engine into a RUNNING
OpenJarvis app: the chat handler reads ``app.state.engine`` per request, so
the next message already uses the new provider — no restart (Settings →
Models & Keys: Save & apply).
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any

# Cloud-API provider selections map onto the OpenJarvis "cloud" engine, which
# routes by model prefix and reads the key from the matching environment
# variable. The user-facing choice ("openai") is what gets persisted; the
# engine key ("cloud") is derived here at build time.
_CLOUD_ENV_KEYS = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "atlascloud": "ATLASCLOUD_API_KEY",
}


def _upgrade_http_scheme(base: str) -> str:
    """Follow the server's OWN http->https redirect (nginx TLS enforcement).

    Strict: upgrade only when the redirect target keeps host+path and merely
    changes the scheme to https. www aliases, docs redirects, timeouts and
    anything else leave the URL untouched — the caller stays honest.
    """
    if not base.startswith("http://"):
        return base
    try:
        import httpx

        r = httpx.get(base, timeout=5, follow_redirects=True)
        final = str(r.url).rstrip("/")
        original = base.rstrip("/")
        if final.startswith("https://") and final[len("https://"):] == original[len("http://"):]:
            return final
    except Exception:
        pass
    return base


def build_engine(wcfg: Any, oj_config: Any = None) -> tuple[str, Any, str] | None:
    """Resolve and construct ``(engine_name, engine, model)`` from WalmAI config.

    *wcfg* is a ``WalmAIConfig``; *oj_config* is an optional pre-loaded
    OpenJarvis config (serve_cmd passes the one it already loaded). Returns
    ``None`` when the picked provider is unavailable or unregistered — an
    explicit provider choice is never silently substituted.
    """
    if oj_config is None:
        from openjarvis.core.config import load_config as oj_load_config

        oj_config = oj_load_config()

    inference = wcfg.inference

    # A user-set custom llama.cpp host/key must be visible BEFORE the engine
    # is constructed (engines read host+key at init).
    if inference.llamacpp_api_key:
        os.environ.setdefault("LLAMACPP_API_KEY", inference.llamacpp_api_key)
    if inference.llamacpp_host:
        try:
            oj_config.engine.llamacpp.host = inference.llamacpp_host
        except Exception:
            pass  # config shape unexpected; the OJ config file mirror still applies

    # Cloud credential mirroring: the cloud engine reads the key from the
    # matching env var at request time, so export it now.
    provider = (inference.provider or "").strip().lower()
    env_name = _CLOUD_ENV_KEYS.get(provider)
    if env_name and inference.api_key:
        os.environ.setdefault(env_name, inference.api_key)
        if env_name == "OPENAI_API_KEY" and inference.base_url:
            os.environ.setdefault("OPENAI_BASE_URL", inference.base_url)
        if env_name == "ANTHROPIC_API_KEY" and inference.base_url:
            os.environ.setdefault("ANTHROPIC_BASE_URL", inference.base_url)

    model = (inference.model or "").strip()
    if model:
        try:
            oj_config.intelligence.default_model = model
        except Exception:
            pass  # frozen config; the engine-level model choice below still applies

    # Cloud selections (openai/anthropic/gemini/openrouter/atlascloud) are
    # served by the OpenJarvis "cloud" engine — map the friendly name.
    engine_key = provider
    if engine_key in _CLOUD_ENV_KEYS:
        engine_key = "cloud"

    # A user-entered base URL for the picked engine must reach the engine
    # constructor: OpenJarvis resolves per-engine hosts from config.engine.*
    # (see _discovery._HOST_MAP), so mirror it there too. Local engines
    # append "/v1" themselves, so a trailing /v1 is stripped first (the
    # engine would otherwise build /v1/v1 paths).
    if engine_key and inference.base_url:
        try:
            from openjarvis.engine._discovery import _HOST_MAP
            from openjarvis.engine.openai_compat_engines import normalize_openai_base_url

            # The server's own 301 (http->https enforcement) is its canonical
            # URL — health probes and chat calls must use it, or every request
            # dies on the redirect the engine client does not follow.
            canonical = _upgrade_http_scheme(inference.base_url.strip())
            host_attr = _HOST_MAP.get(engine_key)
            if host_attr:
                setattr(oj_config.engine, host_attr, normalize_openai_base_url(canonical))
        except Exception:
            pass  # config shape unexpected; WalmAI config still records the choice

    from openjarvis.engine import get_engine

    resolved = get_engine(oj_config, engine_key=engine_key or None)
    if resolved is None:
        return None
    engine_name, engine = resolved

    # Model choice: the user's explicit pick wins; otherwise the first model
    # the engine actually serves; otherwise the engine key itself.
    model_name = model or getattr(getattr(oj_config, "intelligence", None), "default_model", "") or ""
    if not model_name:
        try:
            available = engine.list_models() or []
        except Exception:
            available = []
        if available:
            model_name = available[0]
    model_name = model_name or engine_name
    return engine_name, engine, model_name


def apply_engine_to_app(app: Any, engine_name: str, engine: Any, model: str) -> dict:
    """Hot-swap a freshly built engine into a running OpenJarvis app.

    Swaps ``app.state.engine/model/engine_name`` (the chat handler reads
    state per request), re-points a managed agent's engine, re-bridges the
    automation core (workflows/teams/schedules) and clears this process's
    MCP/CLI engine cache. Telemetry instrumentation is preserved: the event
    bus and GPU/energy monitors of the previous wrapper are reused.
    """
    old = getattr(app.state, "engine", None)
    bus = getattr(app.state, "bus", None)
    if bus is not None:
        try:
            from openjarvis.telemetry.instrumented_engine import InstrumentedEngine

            engine = InstrumentedEngine(
                engine,
                bus,
                gpu_monitor=getattr(old, "_gpu_monitor", None),
                energy_monitor=getattr(old, "_energy_monitor", None),
            )
        except Exception:
            pass  # telemetry wiring failed — chat still works on the raw engine
    app.state.engine = engine
    app.state.model = model
    app.state.engine_name = engine_name

    agent = getattr(app.state, "agent", None)
    if agent is not None:
        try:
            agent._engine = engine
        except Exception:
            pass

    # Automation core (workflows/teams/schedules) talks through the bridge —
    # re-point it at the live engine.
    from walmai import automation

    automation.init(engine, model)

    # CLI/MCP paths in THIS process resolve the engine once and cache it —
    # drop the cache so the next call re-resolves against the new provider.
    from walmai import mcp_cmd

    mcp_cmd._ENGINE_CACHE.clear()

    return {"engine": engine_name, "model": model}


# ---------------------------------------------------------------- boot honesty

DISCONNECTED_CHAT_MSG = (
    "WalmAI booted without a reachable inference engine — the provider in "
    "Settings → Models & Keys is offline. Open Settings → Models & Keys and "
    "Save & apply a reachable provider, or simply wait: the server re-checks "
    "every 20 seconds and hot-applies the moment it comes back."
)


def add_disconnected_guard(app: Any) -> None:
    """Honest 503 on chat paths while no engine is live.

    A boot without a reachable provider still starts the server (so Settings
    and the orb stay usable), but chat must fail with an actionable message
    instead of crashing inside the OpenJarvis handler with a bare 500.
    """
    from fastapi.responses import JSONResponse

    @app.middleware("http")
    async def _disconnected_guard(request, call_next):
        path = request.url.path
        chat_path = path.startswith("/v1/chat") or path == "/v1/completions"
        if chat_path and getattr(app.state, "engine", None) is None:
            return JSONResponse(status_code=503, content={"detail": DISCONNECTED_CHAT_MSG})
        return await call_next(request)


def watchdog_step(app: Any, interval_cfg: Any, oj_config: Any, log: Any) -> bool:
    """One watchdog attempt: if the app is still engine-less, rebuild the
    SAVED provider and hot-apply it the moment it becomes reachable.

    Reloads the WalmAI config every attempt, so a provider change saved while
    disconnected (Settings → Save, without a reachable apply) is picked up.
    Returns True when an engine was applied (the thread should then stop).
    """
    if getattr(app.state, "engine", None) is not None:
        return True  # someone hot-applied in the meantime — nothing to do
    try:
        from walmai import config as wconfig

        wcfg = wconfig.load_config()
        resolved = build_engine(wcfg, oj_config)
    except Exception:
        return False
    if resolved is None:
        return False
    engine_name, engine, model = resolved
    try:
        apply_engine_to_app(app, engine_name, engine, model)
    except Exception:
        return False
    log(f"provider '{engine_name}' came back — engine hot-applied, chat is live")
    return True


def start_engine_watchdog(
    app: Any, interval_cfg: Any, oj_config: Any, log: Any, interval: float = 20.0
) -> threading.Thread:
    """Background thread: retry the saved provider until it answers, then
    hot-apply — no restart, no silent substitution (only the user's explicit
    choice is ever applied, exactly when it becomes reachable)."""

    def _loop() -> None:
        while True:
            try:
                if watchdog_step(app, interval_cfg, oj_config, log):
                    return
            except Exception:
                pass  # watchdog must never take the server down
            time.sleep(interval)

    t = threading.Thread(target=_loop, daemon=True, name="engine-watchdog")
    t.start()
    return t
