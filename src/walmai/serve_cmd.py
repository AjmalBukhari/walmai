"""``walmai serve`` — the WalmAI API server.

WalmAI = OpenJarvis brain + WalmAI voice/branding layer:

1. First run without an AI name -> interactive name setup (the WalmAI flow).
2. Loads the OpenJarvis config (engine/model/agent/memory/tools) and folds the
   WalmAI persona into ``agent.default_system_prompt`` so *every* chat request
   carries the user-chosen identity.
3. Builds the OpenJarvis FastAPI app via ``create_app()`` (full chat, models,
   memory, agents, telemetry routes) and mounts the WalmAI router on top.
4. Auto-picks a free port when the default is held by another app.
"""

from __future__ import annotations

import json
import os
import socket
import sys
import time
from pathlib import Path


def _port_open(port: int, host: str = "127.0.0.1") -> bool:
    try:
        with socket.create_connection((host, port), 0.4):
            return True
    except OSError:
        return False


def frontend_dist() -> Path | None:
    """Directory holding the built HUD (``frontend/dist``), or None.

    Resolves for both a source checkout and a PyInstaller-frozen build: the
    frozen bundle carries the UI under ``_MEIPASS/frontend/dist`` (onefile temp
    extract or onedir ``_internal``), while a checkout uses ``<repo>/frontend/
    dist``. When None, the server runs API-only (the dev flow serves the UI
    through the Vite server instead).
    """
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
    """Serve the built HUD from the API server itself (production / frozen).

    Mounted LAST so every API router (``/v1/*``, ``/api/*``, ``/health``) and
    the FastAPI docs win the match; anything else falls through to the static
    UI. Returns True when a UI was mounted. No-op (False) when ``dist`` is
    absent — the dev flow serves the UI through Vite on its own port.
    """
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


def serve(host: str | None = None, port: int | None = None, *, log_level: str = "info") -> None:
    """Build and run the WalmAI API server (blocks)."""
    from rich.console import Console

    from walmai import branding
    from walmai.config import load_config as walmai_load

    console = Console(stderr=True)
    wcfg = walmai_load()

    # ---- 1. First-run name setup (the WalmAI flow) -----------------------
    if not branding.is_setup():
        from walmai import namesetup

        if sys.stdin.isatty():
            namesetup.run_setup_cli(console)
        else:
            namesetup.setup_from_env()
            if not branding.is_setup():
                console.print(
                    "[yellow]No AI name set yet — using the default 'WalmAI'. "
                    'To pick a name: walmai name "<name>"[/yellow]'
                )

    # ---- 2. OpenJarvis brain config + persona ----------------------------
    from openjarvis.core.config import load_config as oj_load_config

    oj_config = oj_load_config()
    try:
        oj_config.agent.default_system_prompt = branding.persona_system_prompt()
    except Exception as exc:  # config may be frozen/typed; never fatal
        console.print(f"[dim]persona inject skip: {exc}[/dim]")

    # ---- 3. Engine resolution (shared with live provider switching) -------
    # The SAME builder Settings → Models & Keys uses to hot-apply a provider
    # change (engine_resolve.build_engine): WalmAI inference config is
    # authoritative, cloud selections map onto the OpenJarvis "cloud" engine,
    # and a user-entered base URL is mirrored into the OpenJarvis config so
    # the engine constructor sees it. get_engine health-checks the result and
    # never silently substitutes for an explicit choice — a provider that is
    # down leaves the server running DISCONNECTED (watchdog retries it).
    from openjarvis.intelligence import register_builtin_models

    register_builtin_models()
    from walmai.engine_resolve import build_engine

    wcfg_inference = wcfg.inference
    resolved = build_engine(wcfg, oj_config)
    if resolved is None:
        # Honest, NOT fatal: the app still boots in a DISCONNECTED state so
        # Settings → Models & Keys (and the orb) stay reachable and the user
        # can fix the provider. Chat answers with an actionable 503 (guard
        # below), and a watchdog hot-applies the saved provider the moment it
        # comes back — never a silent substitute for the user's explicit pick.
        console.print(
            f"[yellow bold]Engine '{(wcfg_inference.provider or '').strip() or 'auto'}' "
            "is unavailable at boot — starting DISCONNECTED.[/yellow bold]\n"
            "  The app still opens. Chat stays unavailable until a provider is\n"
            "  reachable: fix it in Settings → Models & Keys, or just wait — the\n"
            "  server re-checks every 20s and hot-applies automatically."
        )
        engine_name, engine, model_name = "", None, (wcfg_inference.model or "").strip()
    else:
        engine_name, engine, model_name = resolved

    # The user explicitly picked a model the engine does not serve? Keep their
    # choice and warn — never silently swap in whatever the engine happens to
    # serve.
    preferred_model = (wcfg_inference.model or "").strip()
    if preferred_model and model_name == preferred_model and engine is not None:
        try:
            available = engine.list_models() or []
        except Exception:
            available = []
        if available and preferred_model not in available:
            console.print(
                f"[yellow]Model '{preferred_model}' is not served by engine '{engine_name}'.[/yellow]\n"
                "  Keeping your choice; check Settings → Models & Keys if requests fail."
            )

    # ---- Telemetry wiring (same shape as OpenJarvis system/builder.py) ----
    # An InstrumentedEngine on a shared EventBus feeds a TelemetryStore ->
    # ~/.openjarvis/telemetry.db. This is what powers the System panel's
    # Session stats and /v1/savings (Cost Comparison): without a bus the
    # chat handler skips instrumentation entirely and those counters stay 0.
    # Real GPU power/energy monitors are attached when NVML is available —
    # measured hardware counters only, never modelled estimates.
    bus = None
    if (
        getattr(getattr(oj_config, "telemetry", None), "enabled", True)
        and engine is not None  # nothing to instrument in a disconnected boot
    ):
        try:
            from openjarvis.core.events import EventBus
            from openjarvis.telemetry.instrumented_engine import InstrumentedEngine
            from openjarvis.telemetry.store import TelemetryStore

            bus = EventBus()
            _gpu_monitor = None
            _energy_monitor = None
            try:
                from openjarvis.telemetry.energy_monitor import create_energy_monitor

                _energy_monitor = create_energy_monitor(
                    poll_interval_ms=oj_config.telemetry.gpu_poll_interval_ms,
                    prefer_vendor=oj_config.telemetry.energy_vendor or None,
                    allow_estimates=oj_config.telemetry.allow_energy_estimates,
                )
            except Exception:
                _energy_monitor = None
            if _energy_monitor is None:
                try:
                    from openjarvis.telemetry.gpu_monitor import GpuMonitor

                    if GpuMonitor.available():
                        _gpu_monitor = GpuMonitor(
                            poll_interval_ms=oj_config.telemetry.gpu_poll_interval_ms,
                        )
                except Exception:
                    _gpu_monitor = None
            engine = InstrumentedEngine(
                engine, bus, gpu_monitor=_gpu_monitor, energy_monitor=_energy_monitor
            )
            _telem_store = TelemetryStore(oj_config.telemetry.db_path)
            _telem_store.subscribe_to_bus(bus)
        except Exception as exc:
            console.print(f"[dim]telemetry wiring skipped: {exc}[/dim]")
            bus = None

    # Automation core: bridge the live engine into workflows/teams/schedules,
    # then start the real OpenJarvis TaskScheduler (once/interval/cron).
    from walmai import automation

    automation.init(engine, model_name)

    # ---- 4. FastAPI app: OpenJarvis create_app + WalmAI router -----------
    from openjarvis.server.app import create_app

    # CORS (spec 006, Constitution VI local-first): scoped to exactly the
    # origins WalmAI's clients use — the Vite dev servers, the Capacitor
    # WebView origins (mobile edition), and plain loopback browser tabs.
    # OpenJarvis create_app owns the CORS middleware (outermost, credentials
    # aware); adding a second wildcard middleware here would duplicate ACAO
    # headers and let ANY website in the user's browser read the API.
    # OPENJARVIS_CORS_ORIGINS (comma-separated) still overrides for exotic setups.
    _cors_env = os.environ.get("OPENJARVIS_CORS_ORIGINS", "").strip()
    _cors_origins = (
        None
        if _cors_env
        else [
            # Vite dev servers (desktop dev + direct browser use)
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:5174",
            "http://127.0.0.1:5174",
            # Capacitor WebView origins (mobile edition):
            #   Android -> https://localhost (WebViewAssetLoader)
            #   iOS     -> capacitor://localhost / ionic://localhost
            "https://localhost",
            "http://localhost",
            "capacitor://localhost",
            "ionic://localhost",
        ]
    )
    app = create_app(
        engine,
        model_name,
        config=oj_config,
        engine_name=engine_name,
        bus=bus,
        cors_origins=_cors_origins,
    )
    from walmai.server_routes import router

    app.include_router(router)

    # Automation routes: workflows, teams, schedules, skills, system access,
    # custom inference endpoint — all real, all under /v1/walmai/*.
    from walmai.automation_routes import router as automation_router

    app.include_router(automation_router)

    # Self-update: check/queue/settings surface (the desktop worker thread
    # performs the destructive part — swap + dependency sync + restart).
    from walmai.update_routes import router as update_router

    app.include_router(update_router)
    automation.start_scheduler()

    # Vision routes: real-time camera object detection (NanoDet ONNX).
    from walmai.vision_routes import router as vision_router

    app.include_router(vision_router)

    # Browser routes: WalmAI's own browser — web search + page browsing run
    # through the Obscura headless engine, never an external browser.
    from walmai.browser_routes import router as browser_router

    app.include_router(browser_router)

    # Feature parity: mount OpenUltron's extended routes (managed agents,
    # templates, approvals, connectors, research, savings, speech health)
    # onto the OpenJarvis app. Fully optional — WalmAI runs without it.
    from walmai import ultron_mount

    ultron_mount.mount(app)

    # Voice bridge: the UI's /v1/speech/* routes now speak with WalmAI's own
    # voice pipeline (edge-tts + FX / VoiceStudio, faster-whisper STT) instead
    # of OpenUltron's backend discovery — same contract, integration not fork.
    from walmai.speech_bridge import wire as _wire_speech

    _wire_speech(app)

    # Per-query skill auto-injection (v0.17.x): every chat request gets the
    # most relevant SKILL.md guidance appended to the user's message, so the
    # assistant draws on the skill library without an agent loop or model
    # tool-calling. Pure-ASGI + best-effort: streaming and chat never break.
    from walmai.skill_middleware import SkillInjectionMiddleware

    app.add_middleware(SkillInjectionMiddleware)

    # Boot honesty: chat must not crash with a bare 500 while disconnected,
    # and a provider that was down at boot is retried in the background until
    # it answers (then hot-applied — the user's explicit choice, never a
    # substitute). Both are no-ops when the boot engine resolved normally.
    from walmai.engine_resolve import add_disconnected_guard, start_engine_watchdog

    add_disconnected_guard(app)
    if engine is None:
        start_engine_watchdog(app, wcfg_inference, oj_config, lambda msg: console.print(f"[green]{msg}[/green]"))

    # Serve the built HUD from this same server (production / frozen build):
    # the desktop window then points at the API port and there is no Vite
    # process to bundle. No-op in a source checkout without frontend/dist.
    if mount_frontend(app):
        console.print("[dim]Serving built HUD from this server (no Vite needed).[/dim]")

    # CORS is configured above via create_app(cors_origins=...) — scoped, not
    # wildcard. No extra middleware here (duplicate ACAO headers would break
    # browser clients).

    # ---- 5. Ports -------------------------------------------------------
    bind_host = host or wcfg.server.host or "127.0.0.1"
    bind_port = port if port is not None else wcfg.server.port
    if _port_open(bind_port, bind_host) and not _is_walmai(bind_port):
        chosen = _find_free_port(bind_port, bind_host)
        console.print(
            f"[yellow]Port {bind_port} is already in use — WalmAI API running on {chosen}.[/yellow]"
        )
        bind_port = chosen

    _record_state(bind_host, bind_port)

    # Voice-loop wiring: conversation/wake-word turns ride THIS server's chat
    # pipeline (the agent's tools execute spoken commands). Hand the loop the
    # bound port before uvicorn starts serving.
    from walmai import conversation as _conversation

    _conversation.attach_server(bind_port)

    console.print(
        f"[green bold]WalmAI API server[/green bold] — [bold]{branding.get_name()}[/bold]\n"
        f"  Engine: [cyan]{engine_name}[/cyan]\n"
        f"  Model:  [cyan]{model_name}[/cyan]\n"
        f"  URL:    [cyan]http://{bind_host}:{bind_port}[/cyan]\n"
        f"  WalmAI: [cyan]/v1/walmai/branding[/cyan] · [cyan]/v1/walmai/name[/cyan]"
    )

    # NOTE: WalmAI deliberately does NOT use openjarvis.server.daemon.run_server:
    # that registers in ~/.openjarvis/server.pid and refuses to start when another
    # OpenJarvis-family server (e.g. OpenUltron) is already registered. WalmAI
    # keeps its own state in ~/.walmai/server.json instead.

    # Pre-warm engines (spec 003 Phase 2): load the whisper STT model in a
    # daemon thread so the first voice request is instant. Never blocks startup.
    import threading

    from walmai import voice as _voice

    threading.Thread(target=_voice.prewarm, daemon=True, name="voice-prewarm").start()

    # Pre-build the skill auto-injection index in the background (scanning the
    # whole library takes a couple of seconds). Chat never waits for it — the
    # injection simply activates once the index is ready.
    from walmai import automation as _automation

    threading.Thread(
        target=_automation.prewarm_skill_index,
        daemon=True,
        name="skill-index-prewarm",
    ).start()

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


def _is_walmai(port: int) -> bool:
    """True when *port* already serves a WalmAI server (idempotent starts)."""
    try:
        import httpx

        r = httpx.get(f"http://127.0.0.1:{port}/v1/walmai/info", timeout=2)
        return r.status_code == 200 and "walmai" in r.text
    except Exception:
        return False


if __name__ == "__main__":
    serve()
