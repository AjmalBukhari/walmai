"""WalmAI automation routes — workflows, teams, schedules, skills, system, inference.

Mounted under ``/v1/walmai`` alongside the branding router. All displayed
strings are English. System-control routes enforce the opt-in master switch
(403 when disabled); every executed action is audited.
"""

from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from walmai import automation

router = APIRouter(prefix="/v1/walmai", tags=["walmai-automation"])


def _err(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def _guard(fn, *args, **kwargs):
    """Run an automation call, mapping exceptions to honest HTTP errors."""
    from walmai import system_access

    try:
        return fn(*args, **kwargs)
    except system_access.SystemAccessDenied as exc:
        return _err(str(exc), 403)
    except system_access.SystemAccessUnsupported as exc:
        return _err(str(exc), 501)
    except KeyError as exc:
        return _err(str(exc).strip("'"), 404)
    except ValueError as exc:
        return _err(str(exc), 400)
    except RuntimeError as exc:
        return _err(str(exc), 503)


# ---------------------------------------------------------------------------
# Workflows
# ---------------------------------------------------------------------------


class WorkflowBody(BaseModel):
    id: str = Field(default="", max_length=32)
    name: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=1000)
    steps: list[dict[str, Any]] = Field(default_factory=list)


@router.get("/workflows")
def get_workflows() -> JSONResponse:
    return JSONResponse({"workflows": automation.list_workflows()})


@router.get("/workflows/runs")
def get_workflow_runs(limit: int = 50) -> JSONResponse:
    return JSONResponse({"runs": automation.workflow_runs(limit)})


@router.post("/workflows")
def post_workflow(body: WorkflowBody) -> JSONResponse:
    wf = automation.save_workflow(body.model_dump())
    return JSONResponse({"ok": True, "workflow": wf})


@router.get("/workflows/{wf_id}")
def get_one_workflow(wf_id: str) -> JSONResponse:
    result = _guard(automation.get_workflow, wf_id)
    return result if isinstance(result, JSONResponse) else JSONResponse(result)


@router.put("/workflows/{wf_id}")
def put_workflow(wf_id: str, body: WorkflowBody) -> JSONResponse:
    data = body.model_dump()
    data["id"] = wf_id
    result = _guard(automation.save_workflow, data)
    return result if isinstance(result, JSONResponse) else JSONResponse({"ok": True, "workflow": result})


@router.delete("/workflows/{wf_id}")
def del_workflow(wf_id: str) -> JSONResponse:
    result = _guard(automation.delete_workflow, wf_id)
    return _err("workflow not found", 404) if isinstance(result, JSONResponse) else JSONResponse({"ok": True, "id": wf_id})


class RunBody(BaseModel):
    context: dict[str, Any] = Field(default_factory=dict)


@router.post("/workflows/{wf_id}/run")
def run_workflow(wf_id: str, body: RunBody) -> JSONResponse:
    result = _guard(automation.run_workflow, wf_id, body.context)
    return result if isinstance(result, JSONResponse) else JSONResponse(result)


# ---------------------------------------------------------------------------
# Teams
# ---------------------------------------------------------------------------


class TeamBody(BaseModel):
    id: str = Field(default="", max_length=32)
    name: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=1000)
    roles: list[dict[str, Any]] = Field(default_factory=list)


@router.get("/teams")
def get_teams() -> JSONResponse:
    return JSONResponse({"teams": automation.list_teams()})


@router.get("/teams/runs")
def get_team_runs(team_id: str = "", limit: int = 20) -> JSONResponse:
    return JSONResponse({"runs": automation.team_runs(team_id, limit)})


@router.post("/teams")
def post_team(body: TeamBody) -> JSONResponse:
    result = _guard(automation.save_team, body.model_dump())
    return result if isinstance(result, JSONResponse) else JSONResponse({"ok": True, "team": result})


class TeamRunBody(BaseModel):
    task: str = Field(..., min_length=1, max_length=20000)


@router.post("/teams/{team_id}/run")
def run_team(team_id: str, body: TeamRunBody) -> JSONResponse:
    result = _guard(automation.run_team, team_id, body.task)
    return result if isinstance(result, JSONResponse) else JSONResponse(result)


@router.delete("/teams/{team_id}")
def del_team(team_id: str) -> JSONResponse:
    automation.delete_team(team_id)
    return JSONResponse({"ok": True, "id": team_id})


# ---------------------------------------------------------------------------
# Schedules (real OpenJarvis TaskScheduler)
# ---------------------------------------------------------------------------


class ScheduleBody(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=20000)
    schedule_type: str = Field(..., pattern="^(once|interval|cron)$")
    schedule_value: str = Field(..., min_length=1, max_length=200)
    agent: str = Field(default="simple", max_length=64)
    tools: str = Field(default="", max_length=500)
    timezone: str = Field(default="", max_length=64)


@router.get("/schedules")
def get_schedules() -> JSONResponse:
    return JSONResponse({"tasks": automation.list_schedules()})


@router.post("/schedules")
def post_schedule(body: ScheduleBody) -> JSONResponse:
    result = _guard(
        automation.create_schedule,
        body.prompt,
        body.schedule_type,
        body.schedule_value,
        agent=body.agent,
        tools=body.tools,
        timezone=body.timezone,
    )
    return result if isinstance(result, JSONResponse) else JSONResponse({"ok": True, "task": result})


@router.get("/schedules/{task_id}/runs")
def get_schedule_runs(task_id: str, limit: int = 20) -> JSONResponse:
    try:
        return JSONResponse({"runs": automation.schedule_runs(task_id, limit)})
    except KeyError:
        return _err("task not found", 404)


@router.post("/schedules/{task_id}/pause")
def pause_schedule(task_id: str) -> JSONResponse:
    try:
        automation.scheduler().pause_task(task_id)
    except KeyError:
        return _err("task not found", 404)
    return JSONResponse({"ok": True})


@router.post("/schedules/{task_id}/resume")
def resume_schedule(task_id: str) -> JSONResponse:
    try:
        automation.scheduler().resume_task(task_id)
    except KeyError:
        return _err("task not found", 404)
    return JSONResponse({"ok": True})


@router.post("/schedules/{task_id}/cancel")
def cancel_schedule(task_id: str) -> JSONResponse:
    try:
        automation.scheduler().cancel_task(task_id)
    except KeyError:
        return _err("task not found", 404)
    return JSONResponse({"ok": True})


@router.post("/schedules/{task_id}/run-now")
def run_schedule_now(task_id: str) -> JSONResponse:
    result = _guard(automation.run_schedule_now, task_id)
    return result if isinstance(result, JSONResponse) else JSONResponse(result)


@router.delete("/schedules/{task_id}")
def delete_schedule(task_id: str) -> JSONResponse:
    try:
        automation.delete_schedule(task_id)
    except KeyError:
        return _err("task not found", 404)
    return JSONResponse({"ok": True})


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------


class SkillCreateBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    description: str = Field(default="", max_length=1000)
    steps: list[dict[str, Any]] = Field(default_factory=list)


class SkillRunBody(BaseModel):
    context: dict[str, Any] = Field(default_factory=dict)


class LibraryDirsBody(BaseModel):
    path: str = Field(..., min_length=1, max_length=500)
    remove: bool = False


class ActivateBody(BaseModel):
    names: list[str] = Field(default_factory=list)


@router.get("/skills")
def get_skills() -> JSONResponse:
    return JSONResponse(
        {
            "installed": automation.installed_skills(),
            "library": automation.library_skills(),
            "active": automation.active_skill_names(),
            "library_dirs": automation.library_dirs(),
        }
    )


@router.post("/skills")
def create_skill(body: SkillCreateBody) -> JSONResponse:
    result = _guard(automation.create_skill_toml, body.name, body.description, body.steps)
    return result if isinstance(result, JSONResponse) else JSONResponse({"ok": True, "path": result})


@router.delete("/skills/{name}")
def delete_skill(name: str) -> JSONResponse:
    removed = automation.delete_skill(name)
    return JSONResponse({"ok": True, "removed": removed})


@router.post("/skills/{name}/run")
def run_skill(name: str, body: SkillRunBody) -> JSONResponse:
    result = _guard(automation.run_skill, name, body.context)
    return result if isinstance(result, JSONResponse) else JSONResponse(result)


@router.post("/skills/library-dirs")
def update_library_dirs(body: LibraryDirsBody) -> JSONResponse:
    dirs = [d for d in automation.library_dirs() if d != body.path]
    if not body.remove:
        dirs.append(body.path)
    automation.set_library_dirs(dirs)
    return JSONResponse({"ok": True, "library_dirs": automation.library_dirs()})


@router.post("/skills/activate")
def activate_skills(body: ActivateBody) -> JSONResponse:
    names = automation.set_active_skills(body.names)
    return JSONResponse({"ok": True, "active": names})


# ---------------------------------------------------------------------------
# System access (opt-in, audited)
# ---------------------------------------------------------------------------


class AccessBody(BaseModel):
    enabled: bool


class MouseBody(BaseModel):
    action: str = Field(..., pattern="^(move|click|scroll)$")
    x: int | None = None
    y: int | None = None
    button: str = Field(default="left", max_length=16)
    clicks: int = Field(default=1, ge=1, le=8)
    amount: int = 0


class KeyboardBody(BaseModel):
    text: str = Field(default="", max_length=4000)
    key: str = Field(default="", max_length=32)


class LaunchBody(BaseModel):
    target: str = Field(..., min_length=1, max_length=500)


@router.get("/system/info")
def system_info() -> JSONResponse:
    from walmai import system_access

    return JSONResponse(system_access.info())


@router.post("/system/access")
def set_system_access(body: AccessBody) -> JSONResponse:
    from walmai import config as wconfig
    from walmai import system_access

    cfg = wconfig.load_config()
    cfg.system.access_enabled = bool(body.enabled)
    wconfig.save_config(cfg)
    system_access.audit("access_toggled", f"enabled={body.enabled}")
    return JSONResponse({"ok": True, "access_enabled": cfg.system.access_enabled})


@router.post("/system/screenshot")
def take_screenshot() -> JSONResponse:
    from walmai import system_access

    result = _guard(system_access.screenshot)
    if isinstance(result, JSONResponse):
        return result
    try:
        data = result.read_bytes()
    except OSError as exc:
        return _err(f"screenshot read failed: {exc}", 500)
    return JSONResponse(
        {
            "ok": True,
            "mime": "image/png",
            "bytes": len(data),
            "data": base64.b64encode(data).decode("ascii"),
        }
    )


@router.post("/system/mouse")
def mouse_action(body: MouseBody) -> JSONResponse:
    from walmai import system_access

    result = _guard(_mouse_impl, body)
    return result if isinstance(result, JSONResponse) else JSONResponse({"ok": True})


def _mouse_impl(body: MouseBody) -> None:
    from walmai import system_access

    if body.action == "move":
        if body.x is None or body.y is None:
            raise ValueError("move requires x and y")
        system_access.mouse_move(body.x, body.y)
    elif body.action == "click":
        system_access.mouse_click(button=body.button, clicks=body.clicks)
    elif body.action == "scroll":
        system_access.mouse_scroll(body.amount)


@router.post("/system/keyboard")
def keyboard_action(body: KeyboardBody) -> JSONResponse:
    from walmai import system_access

    result = _guard(_keyboard_impl, body)
    return result if isinstance(result, JSONResponse) else JSONResponse({"ok": True})


def _keyboard_impl(body: KeyboardBody) -> None:
    from walmai import system_access

    if body.key:
        system_access.keyboard_key(body.key)
    elif body.text:
        system_access.keyboard_text(body.text)
    else:
        raise ValueError("provide text or key")


@router.post("/system/launch")
def launch_target(body: LaunchBody) -> JSONResponse:
    from walmai import system_access

    result = _guard(system_access.launch, body.target)
    return result if isinstance(result, JSONResponse) else JSONResponse({"ok": True})


@router.get("/system/audit")
def system_audit(limit: int = 50) -> JSONResponse:
    from walmai import system_access

    return JSONResponse({"entries": system_access.audit_tail(limit)})


class VolumeBody(BaseModel):
    action: str = Field(..., pattern="^(up|down|mute|set)$")
    level: float | None = Field(default=None, ge=0.0, le=1.0)
    steps: int = Field(default=1, ge=1, le=50)


class MediaBody(BaseModel):
    action: str = Field(..., min_length=1, max_length=32)


class WindowBody(BaseModel):
    action: str = Field(..., pattern="^(minimize|maximize|restore|move|resize)$")
    x: int | None = None
    y: int | None = None
    width: int | None = None
    height: int | None = None


class PowerBody(BaseModel):
    action: str = Field(..., pattern="^(lock|sleep|shutdown|cancel_shutdown)$")


@router.get("/system/volume")
def get_volume() -> JSONResponse:
    from walmai import system_access

    try:
        return JSONResponse({"volume": system_access.volume_get()})
    except system_access.SystemAccessDenied as exc:
        return _err(str(exc), 403)


@router.post("/system/volume")
def set_volume(body: VolumeBody) -> JSONResponse:
    from walmai import system_access

    result = _guard(_volume_impl, body)
    return result if isinstance(result, JSONResponse) else JSONResponse({"ok": True, "volume": result})


def _volume_impl(body: VolumeBody):
    from walmai import system_access

    if body.action == "set":
        if body.level is None:
            raise ValueError("set requires level (0.0-1.0)")
        system_access.volume_set(body.level)
    else:
        system_access.volume_steps(body.action, body.steps)
    return system_access.volume_get()


@router.post("/system/media")
def media_action(body: MediaBody) -> JSONResponse:
    from walmai import system_access

    result = _guard(system_access.media_action, body.action)
    return result if isinstance(result, JSONResponse) else JSONResponse({"ok": True})


@router.get("/system/window")
def get_window() -> JSONResponse:
    from walmai import system_access

    result = _guard(system_access.foreground_window)
    return result if isinstance(result, JSONResponse) else JSONResponse(result)


@router.post("/system/window")
def window_action(body: WindowBody) -> JSONResponse:
    from walmai import system_access

    result = _guard(
        system_access.window_action, body.action, body.x, body.y, body.width, body.height
    )
    return result if isinstance(result, JSONResponse) else JSONResponse(result)


@router.post("/system/power")
def power_action(body: PowerBody) -> JSONResponse:
    from walmai import system_access

    result = _guard(system_access.power_action, body.action)
    return result if isinstance(result, JSONResponse) else JSONResponse({"ok": True, "result": result})


@router.delete("/system/audit")
def clear_audit() -> JSONResponse:
    from walmai import system_access

    removed = system_access.audit_clear()
    return JSONResponse({"ok": True, "removed": removed})


# ---------------------------------------------------------------------------
# Inference — custom llama.cpp endpoint
# ---------------------------------------------------------------------------


class LlamaCppBody(BaseModel):
    host: str = Field(default="", max_length=500)
    api_key: str = Field(default="", max_length=500)
    clear: bool = False


@router.get("/inference/llamacpp")
def get_llamacpp() -> JSONResponse:
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    return JSONResponse(
        {
            "host": cfg.inference.llamacpp_host,
            "api_key_set": bool(cfg.inference.llamacpp_api_key),
        }
    )


@router.post("/inference/llamacpp")
def set_llamacpp(body: LlamaCppBody) -> JSONResponse:
    """Persist a custom llama.cpp endpoint.

    Writes the host into the OpenJarvis config (``[engine.llamacpp]``) and the
    API key into the WalmAI config + process environment. The engine reads
    these at construction time, so a server restart is required — the UI says
    so honestly instead of pretending a reload is instant.
    """
    import os

    from walmai import config as wconfig

    cfg = wconfig.load_config()
    host = body.host.strip().rstrip("/")
    if body.clear:
        host = ""
        cfg.inference.llamacpp_host = ""
        cfg.inference.llamacpp_api_key = ""
        os.environ.pop("LLAMACPP_API_KEY", None)
    else:
        if host and not re.match(r"^https?://", host):
            host = "http://" + host
        cfg.inference.llamacpp_host = host
        if body.api_key.strip():
            cfg.inference.llamacpp_api_key = body.api_key.strip()
            os.environ["LLAMACPP_API_KEY"] = body.api_key.strip()
    wconfig.save_config(cfg)

    # Mirror the host into the OpenJarvis config so the next start picks it up.
    from openjarvis.core.paths import get_config_dir

    if host:
        try:
            import tomlkit

            oj_path = get_config_dir() / "config.toml"
            oj_path.parent.mkdir(parents=True, exist_ok=True)
            doc = tomlkit.parse(oj_path.read_text(encoding="utf-8")) if oj_path.exists() else tomlkit.document()
            if "engine" not in doc:
                doc.add("engine", tomlkit.table())
            eng = doc["engine"]
            if "llamacpp" not in eng:
                eng.add("llamacpp", tomlkit.table())
            eng["llamacpp"]["host"] = host
            tmp = oj_path.with_suffix(".toml.tmp")
            tmp.write_text(tomlkit.dumps(doc), encoding="utf-8")
            os.replace(tmp, oj_path)
        except Exception:
            pass  # WalmAI config is the source of truth; OJ mirror is best-effort
    elif cfg.inference.llamacpp_host == "":
        # Cleared: remove the mirror key so discovery falls back to defaults.
        try:
            import tomlkit

            oj_path = get_config_dir() / "config.toml"
            if oj_path.exists():
                doc = tomlkit.parse(oj_path.read_text(encoding="utf-8"))
                if "engine" in doc and "llamacpp" in doc["engine"]:
                    del doc["engine"]["llamacpp"]["host"]
                    tmp = oj_path.with_suffix(".toml.tmp")
                    tmp.write_text(tomlkit.dumps(doc), encoding="utf-8")
                    os.replace(tmp, oj_path)
        except Exception:
            pass

    return JSONResponse(
        {
            "ok": True,
            "host": cfg.inference.llamacpp_host,
            "api_key_set": bool(cfg.inference.llamacpp_api_key),
            "restart_required": True,
        }
    )


class ProviderBody(BaseModel):
    provider: str = Field(default="", max_length=120)
    model: str = Field(default="", max_length=200)
    base_url: str = Field(default="", max_length=500)
    api_key: str = Field(default="", max_length=500)


# Cloud-API provider selections map onto the OpenJarvis "cloud" engine, which
# routes by model prefix and reads the key from the matching environment
# variable. The mapping + engine builder live in engine_resolve so server
# startup and live provider switching (Save & apply) share one source of
# truth. Re-exported here for existing imports.
from walmai.engine_resolve import (  # noqa: E402
    _CLOUD_ENV_KEYS,
    _upgrade_http_scheme,
    apply_engine_to_app,
    build_engine,
)

# Default endpoints per known provider — the Test button uses these when the
# user has not typed a URL. Real addresses of the real services/engines.
_PROVIDER_DEFAULT_URLS = {
    "ollama": "http://localhost:11434",
    "llamacpp": "http://localhost:8080",
    "lmstudio": "http://localhost:1234",
    "vllm": "http://localhost:8000",
    "sglang": "http://localhost:30000",
    "mlx": "http://localhost:8080",
    "exo": "http://localhost:52415",
    "nexa": "http://localhost:18181",
    "uzu": "http://localhost:8000",
    "lemonade": "http://localhost:13305",
    "apple_fm": "http://localhost:8079",
    "afm": "http://localhost:8079",
    "nim": "https://integrate.api.nvidia.com/v1",
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com",
    "gemini": "https://generativelanguage.googleapis.com",
    "openrouter": "https://openrouter.ai/api/v1",
}


@router.get("/inference/provider")
def get_provider(request: Request) -> JSONResponse:
    """Current provider/model preference + the engines WalmAI can route to.

    ``engines`` lists every engine key registered in OpenJarvis (the values
    the provider field accepts). ``active`` is what the RUNNING server uses
    right now — after Save & apply it reflects the hot-swapped engine.
    """
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    engines: list[str] = []
    try:
        import openjarvis.engine  # noqa: F401  (triggers engine registration)
        from openjarvis.core.registry import EngineRegistry

        engines = sorted(EngineRegistry.keys())
    except Exception:
        engines = []
    state = getattr(request.app, "state", None)
    active = {
        "engine": str(getattr(state, "engine_name", "") or ""),
        "model": str(getattr(state, "model", "") or ""),
    }
    return JSONResponse(
        {
            "provider": cfg.inference.provider,
            "model": cfg.inference.model,
            "base_url": cfg.inference.base_url,
            "api_key_set": bool(cfg.inference.api_key),
            "engines": engines,
            "active": active,
        }
    )


@router.post("/inference/provider")
def set_provider(body: ProviderBody, request: Request) -> JSONResponse:
    """Persist the user-chosen provider/model/endpoint/credential — AND apply
    it live.

    An explicit provider is authoritative: the server will NOT silently
    substitute another engine. After saving, the engine is rebuilt from the
    new config and hot-swapped into the running app (the chat handler reads
    ``app.state.engine`` per request), so the next message already uses the
    new provider — no restart. If the new provider is down or unbuildable the
    current engine is left untouched and the response says so honestly
    (``applied: false`` + ``apply_error``).
    """
    import os

    from walmai import config as wconfig

    cfg = wconfig.load_config()
    provider = body.provider.strip().lower()
    cfg.inference.provider = provider
    cfg.inference.model = body.model.strip()
    # When the server itself 301-redirects http -> https, store its canonical
    # URL — the engine client does not follow redirects, and the field shows
    # the stored value after refresh (visible, never a silent swap).
    cfg.inference.base_url = _upgrade_http_scheme(body.base_url.strip().rstrip("/"))
    if body.api_key.strip():
        cfg.inference.api_key = body.api_key.strip()
    elif not provider:
        # Clearing the provider choice also clears the stored credential.
        cfg.inference.api_key = ""
    wconfig.save_config(cfg)

    # Mirror the credential into the process environment now: the cloud
    # engine reads keys from env at request time.
    env_name = _CLOUD_ENV_KEYS.get(provider)
    if env_name:
        if cfg.inference.api_key:
            os.environ[env_name] = cfg.inference.api_key
        else:
            os.environ.pop(env_name, None)
    if provider == "llamacpp" and cfg.inference.api_key:
        os.environ["LLAMACPP_API_KEY"] = cfg.inference.api_key

    # ---- live apply: rebuild the engine and hot-swap it (no restart) ----
    applied = False
    active_engine = ""
    active_model = ""
    apply_error = ""
    try:
        built = build_engine(cfg)
        if built is None:
            apply_error = (
                f"Provider '{provider or 'auto-discover'}' is not reachable or not "
                "registered — the choice is saved and the current engine is left "
                "untouched. Start it (or use Test connection), then save again."
            )
        else:
            engine_name, engine, model_name = built
            apply_engine_to_app(request.app, engine_name, engine, model_name)
            applied = True
            active_engine, active_model = engine_name, model_name
    except Exception as exc:  # a failed apply must never lose the saved choice
        apply_error = f"Saved, but live apply failed: {exc}"

    return JSONResponse(
        {
            "ok": True,
            "provider": cfg.inference.provider,
            "model": cfg.inference.model,
            "base_url": cfg.inference.base_url,
            "api_key_set": bool(cfg.inference.api_key),
            "applied": applied,
            "active_engine": active_engine,
            "active_model": active_model,
            "apply_error": apply_error,
            "restart_required": not applied,
        }
    )


@router.get("/inference/models")
def list_served_models(request: Request) -> JSONResponse:
    """Models the RUNNING engine actually serves — the Settings model
    dropdown's auto-fetch source.

    ``active_model`` is what the server uses right now (the UI's default
    selection). When the picked provider is NOT the running engine, the
    panel falls back to POST /inference/test, which lists models from
    wherever the user pointed it.
    """
    state = getattr(request.app, "state", None)
    engine = getattr(state, "engine", None)
    models: list[str] = []
    if engine is not None:
        try:
            models = sorted(set(engine.list_models() or []))
        except Exception:
            models = []
    return JSONResponse(
        {
            "ok": engine is not None,
            "engine": str(getattr(state, "engine_name", "") or ""),
            "active_model": str(getattr(state, "model", "") or ""),
            "models": models,
        }
    )


class ProviderTestBody(BaseModel):
    provider: str = Field(default="", max_length=120)
    base_url: str = Field(default="", max_length=500)
    api_key: str = Field(default="", max_length=500)


@router.post("/inference/test")
def test_provider(body: ProviderTestBody) -> JSONResponse:
    """Actually connect to the chosen provider and list its models.

    A real network check (server-side, no CORS): Ollama ``/api/tags``,
    Anthropic ``/v1/models``, Gemini ``/v1beta/models``, and the
    OpenAI-compatible ``/models`` for everything else. Returns the honest
    result — success with model count, or the failure verbatim.
    """
    import time

    provider = body.provider.strip().lower()
    if not provider:
        return _err("Pick a provider first.")
    base = body.base_url.strip().rstrip("/")
    if not base:
        base = _PROVIDER_DEFAULT_URLS.get(provider, "")
    if not base:
        return _err(f"No endpoint URL is known for provider '{provider}' — enter a server URL.")
    if not re.match(r"^https?://", base):
        base = "http://" + base
    key = body.api_key.strip()
    if not key:
        # Fall back to the stored credential ONLY for the stored provider —
        # a stored key is never sent to a different provider's endpoint.
        from walmai import config as wconfig

        saved = wconfig.load_config().inference
        if provider == (saved.provider or "").strip().lower():
            key = saved.api_key

    if provider == "anthropic" and not key:
        return _err("Anthropic requires an API key (sk-ant-...).")
    if provider == "gemini" and not key:
        return _err("Google Gemini requires an API key (AI...).")
    if provider == "openai" and not key:
        return _err("OpenAI requires an API key (sk-...).")

    import httpx

    t0 = time.time()
    try:
        if provider == "ollama":
            r = httpx.get(f"{base}/api/tags", timeout=15, follow_redirects=True)
            r.raise_for_status()
            models = [str(m.get("name", "")) for m in r.json().get("models", [])]
        elif provider == "anthropic":
            r = httpx.get(
                f"{base}/v1/models",
                headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                timeout=15,
                follow_redirects=True,
            )
            r.raise_for_status()
            models = [str(m.get("id", "")) for m in r.json().get("data", [])]
        elif provider == "gemini":
            r = httpx.get(f"{base}/v1beta/models", params={"key": key}, timeout=15, follow_redirects=True)
            r.raise_for_status()
            models = [
                str(m.get("name", "")).split("/", 1)[-1]
                for m in r.json().get("models", [])
            ]
        else:
            # OpenAI-compatible: openai, openrouter, llamacpp, lmstudio, vllm,
            # sglang, mlx, exo, nexa, uzu, lemonade, nim, litellm, afm, ...
            headers = {"Authorization": f"Bearer {key}"} if key else {}
            r = httpx.get(f"{base}/models", headers=headers, timeout=15, follow_redirects=True)
            if r.status_code == 404 and not base.rstrip("/").endswith("/v1"):
                # Some servers only mount the OpenAI API under /v1 — retry there.
                r = httpx.get(f"{base}/v1/models", headers=headers, timeout=15, follow_redirects=True)
            r.raise_for_status()
            data = r.json().get("data", r.json().get("models", []))
            models = [str(m.get("id", m.get("name", "")) if isinstance(m, dict) else m) for m in data]
        latency_ms = int((time.time() - t0) * 1000)
        return JSONResponse(
            {"ok": True, "provider": provider, "url": base, "model_count": len(models), "models": models[:100], "latency_ms": latency_ms}
        )
    except httpx.HTTPStatusError as exc:
        latency_ms = int((time.time() - t0) * 1000)
        return JSONResponse(
            {
                "ok": False,
                "provider": provider,
                "url": base,
                "error": f"HTTP {exc.response.status_code} from {exc.request.url}",
                "latency_ms": latency_ms,
            }
        )
    except Exception as exc:
        latency_ms = int((time.time() - t0) * 1000)
        return JSONResponse(
            {"ok": False, "provider": provider, "url": base, "error": str(exc), "latency_ms": latency_ms}
        )


class OrbColorBody(BaseModel):
    color: str = Field(default="", max_length=32)


@router.get("/orb-color")
def get_orb_color() -> JSONResponse:
    from walmai import config as wconfig

    return JSONResponse({"color": wconfig.load_config().desktop.orb_color})


@router.post("/orb-color")
def set_orb_color(body: OrbColorBody) -> JSONResponse:
    """Persist the overlay orb's theme colour (hex) — the desktop watcher
    picks the change up within a second and re-renders the orb."""
    color = body.color.strip()
    if not re.match(r"^#?[0-9a-fA-F]{6}$", color):
        return _err("Colour must be a hex value like #e10600.")
    if not color.startswith("#"):
        color = "#" + color
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    cfg.desktop.orb_color = color.lower()
    wconfig.save_config(cfg)
    return JSONResponse({"ok": True, "color": cfg.desktop.orb_color})