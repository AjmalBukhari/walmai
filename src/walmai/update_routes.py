"""Update routes — the Settings surface for WalmAI self-update.

``GET  /v1/walmai/update/status``    what is installed vs published + last action
``POST /v1/walmai/update/check``     force a fresh check (synchronous, read-only)
``POST /v1/walmai/update/apply``     queue an apply for the desktop worker
``POST /v1/walmai/update/settings``  auto-apply toggle / interval / repo

The worker thread (desktop shell) owns the destructive part — download, swap,
dependency sync, restart — so the API process never mutates its own code
mid-request. Everything is honest about failures (offline, no repo, bad
archive): the UI shows the error verbatim.
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from walmai import update_cmd

router = APIRouter(prefix="/v1/walmai/update", tags=["update"])


class UpdateSettingsBody(BaseModel):
    repo: str | None = None
    auto_apply: bool | None = None
    check_interval_min: int | None = None


@router.get("/status")
def update_status() -> JSONResponse:
    from walmai import config as wconfig
    from walmai import __version__

    cfg = wconfig.load_config()
    repo = update_cmd.resolve_repo(None, cfg.update.repo)
    return JSONResponse(
        {
            "current": __version__,
            "repo": repo,
            "auto_apply": cfg.update.auto_apply,
            "check_interval_min": cfg.update.check_interval_min,
            "status": update_cmd.read_status(),
        }
    )


@router.post("/check")
def update_check() -> JSONResponse:
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    repo = update_cmd.resolve_repo(None, cfg.update.repo)
    info = update_cmd.check_update(repo)
    merged = update_cmd.record_check(info)
    return JSONResponse(merged)


@router.post("/apply")
def update_apply() -> JSONResponse:
    """Queue the apply — the desktop worker performs it and restarts services.

    Standalone ``walmai serve`` (no desktop shell) has no worker: the CLI
    ``walmai update --apply`` is the supported path there, and the response
    says so plainly instead of pretending.
    """
    update_cmd.request_apply()
    return JSONResponse(
        {
            "queued": True,
            "note": "The desktop shell downloads, swaps, re-syncs and restarts in the background; watch Settings → About for progress.",
        }
    )


@router.post("/settings")
def update_settings(body: UpdateSettingsBody) -> JSONResponse:
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    if body.repo is not None:
        cfg.update.repo = body.repo.strip()
    if body.auto_apply is not None:
        cfg.update.auto_apply = bool(body.auto_apply)
    if body.check_interval_min is not None:
        cfg.update.check_interval_min = max(5, int(body.check_interval_min))
    wconfig.save_config(cfg)
    return JSONResponse(
        {
            "ok": True,
            "repo": cfg.update.repo,
            "auto_apply": cfg.update.auto_apply,
            "check_interval_min": cfg.update.check_interval_min,
        }
    )
