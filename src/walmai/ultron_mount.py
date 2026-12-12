"""Mount OpenUltron's extended routes onto the WalmAI server (feature parity).

WalmAI's brain is OpenJarvis (path dependency, ``import openjarvis``). The
shipped interface is OpenUltron's frontend, which expects a few routes the
OpenJarvis factory does not serve: ``/v1/managed-agents``, ``/v1/templates``,
``/v1/approvals/*``, connectors, research, savings, speech health, etc.

OpenUltron is an Apache-2.0 fork of the same codebase whose *import package*
is ``ultron`` (its distribution name collides with OpenJarvis, so it can never
be pip-installed alongside it). We therefore integrate it the honest way:
add its ``src/`` to ``sys.path`` at runtime and import its routers as a
library — no code copied, no duplication (Constitution VII).

Everything here is optional and guarded: if OpenUltron is missing or fails to
import, WalmAI keeps running on the OpenJarvis brain alone and ``doctor``
reports what mounted.

Location resolution (first hit wins):
1. ``WALMAI_ULTRON_SRC`` env var (path to the directory containing ``ultron/``)
2. ``../OpenUltron/src`` relative to the WalmAI repo root (sibling checkout)
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

_mounted: list[str] = []
_failed: list[tuple[str, str]] = []


def _candidates() -> list[Path]:
    out: list[Path] = []
    env = os.environ.get("WALMAI_ULTRON_SRC")
    if env:
        out.append(Path(env))
    root = Path(__file__).resolve().parents[2]  # .../walmai
    out.append(root.parent / "OpenUltron" / "src")
    out.append(root.parent / "openultron" / "src")
    return out


def find_ultron_src() -> Path | None:
    for c in _candidates():
        try:
            if (c / "ultron" / "__init__.py").exists():
                return c
        except OSError:
            continue
    return None


def ensure_on_path() -> Path | None:
    """Put OpenUltron's src on sys.path (idempotent). Returns the dir or None."""
    src = find_ultron_src()
    if src is None:
        return None
    s = str(src)
    if s not in sys.path:
        sys.path.insert(0, s)
    return src


def _try(name: str, fn) -> bool:
    try:
        fn()
        _mounted.append(name)
        return True
    except Exception as exc:  # noqa: BLE001 — every router is optional
        _failed.append((name, f"{type(exc).__name__}: {exc}"))
        logger.debug("walmai ultron mount: skipped %s (%s)", name, exc)
        return False


def _ensure_state(app, **defaults) -> None:
    """Guarantee app.state contract keys exist (fork-compatible names)."""
    import time

    defaults.setdefault("session_start", time.time())
    for key, value in defaults.items():
        try:
            if not hasattr(app.state, key) or getattr(app.state, key) is None:
                setattr(app.state, key, value)
        except Exception:  # noqa: BLE001 — frozen state is unlikely but fatal-free
            pass


def _agent_manager(app) -> None:
    """Create OpenUltron's AgentManager (managed-agents + templates routes).

    Mirrors ``ultron.cli.serve``: sqlite under the OpenJarvis config dir,
    zombie running→idle rows swept on boot. The scheduler/executor (cron
    agents) stay in the backlog — on-demand managed agent routes work with
    the manager alone.
    """
    from ultron.agents.manager import AgentManager

    try:
        from ultron.core.config import get_config_dir

        db = str(Path(get_config_dir()) / "agents.db")
    except Exception:  # noqa: BLE001
        db = None
    if db is None:
        from walmai.config import state_dir

        db = str(state_dir().parent / ".openjarvis" / "agents.db")
    app.state.agent_manager = AgentManager(db_path=db, clear_stale_running=True)


def mount(app, *, with_agent_manager: bool = True) -> list[str]:
    """Mount OpenUltron routers onto *app*. Returns mounted router names.

    Safe to call when OpenUltron is absent — returns [] and records nothing.
    Duplicate paths with the OpenJarvis factory are harmless: FastAPI matches
    the first registered route, and WalmAI registers OpenJarvis first.
    """
    _mounted.clear()
    _failed.clear()
    src = ensure_on_path()
    if src is None:
        return _mounted

    _ensure_state(
        app,
        agent_manager=None,
        agent_scheduler=None,
        speech_backend=None,
        memory_backend=None,
        memory_service=None,
        trace_store=None,
        capability_policy=None,
        rate_limiter=None,
        audit_logger=None,
        channel_bridge=None,
        api_key="",
        engine_name=getattr(app.state, "engine_name", "") or "",
        agent_name=getattr(app.state, "agent_name", "") or "",
    )
    if not getattr(app.state, "session_start", None):
        import time

        app.state.session_start = time.time()

    if with_agent_manager:
        _try("agent_manager", lambda: _agent_manager(app))

    # The big one: approvals, agents, memory, traces, telemetry, skills,
    # sessions, budget, metrics, websocket, learning, speech, feedback,
    # optimize + managed-agents/templates (guarded on agent_manager) + ws bridge.
    _try("api_routes.include_all_routes", lambda: _include_all(app))

    # Standalone router factories from OpenUltron's app factory.
    def _mount_named(module_path: str, attr: str, factory: bool = False) -> None:
        def fn():
            import importlib

            mod = importlib.import_module(module_path)
            router = getattr(mod, attr)
            if factory:
                router = router()
            app.include_router(router)

        _try(f"{module_path.split('.')[-1]}.{attr}", fn)

    _mount_named("ultron.server.routes", "router")
    _mount_named("ultron.server.dashboard", "dashboard_router")
    _mount_named("ultron.server.comparison", "comparison_router")
    _mount_named("ultron.server.connectors_router", "create_connectors_router", factory=True)
    _mount_named("ultron.server.digest_routes", "create_digest_router", factory=True)
    _mount_named("ultron.server.upload_router", "router")
    _mount_named("ultron.server.research_router", "router")
    _mount_named("ultron.server.analytics_routes", "router")
    _mount_named("ultron.server.ultron_brain", "ultron_router")

    logger.info(
        "walmai: OpenUltron mount — %d router group(s) mounted, %d skipped",
        len(_mounted),
        len(_failed),
    )
    return _mounted


def _include_all(app) -> None:
    from ultron.server.api_routes import include_all_routes

    include_all_routes(app)


def mount_report() -> dict:
    """What mounted / what didn't — for ``walmai doctor`` and /info."""
    return {"mounted": list(_mounted), "failed": [n for n, _ in _failed]}