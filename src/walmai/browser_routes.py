"""WalmAI browser routes — WalmAI's own browser (Obscura engine).

Mounted under ``/v1/walmai/browser``. Web search and page browsing run
through the Obscura headless engine on the server — never through an
external browser. Every error is honest (engine missing, bad URL, engine
timeout) so the UI can surface the real state.
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from walmai import browser

router = APIRouter(prefix="/v1/walmai/browser", tags=["walmai-browser"])


def _err(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


class SearchBody(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=10, ge=1, le=25)


class FetchBody(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    format: str = Field(default="markdown")


@router.get("/status")
def get_status() -> JSONResponse:
    return JSONResponse(browser.service.status())


@router.post("/engine/download")
def post_engine_download() -> JSONResponse:
    snap = browser.service.status()
    if snap["installed"]:
        return JSONResponse({"ok": True, "already": True, **snap})
    if snap["download_active"]:
        return JSONResponse({"ok": True, "started": False, "already_active": True})
    browser.service.download_engine()
    return JSONResponse({"ok": True, "started": True})


@router.post("/search")
def post_search(body: SearchBody) -> JSONResponse:
    try:
        result = browser.service.search(body.query, limit=body.limit)
    except browser.BrowserError as exc:
        return _err(str(exc), exc.status)
    except Exception as exc:  # noqa: BLE001 — surface honestly
        return _err(f"Search failed: {exc}", 503)
    return JSONResponse(result)


@router.post("/fetch")
def post_fetch(body: FetchBody) -> JSONResponse:
    try:
        result = browser.service.fetch_page(body.url, fmt=body.format)
    except browser.BrowserError as exc:
        return _err(str(exc), exc.status)
    except Exception as exc:  # noqa: BLE001 — surface honestly
        return _err(f"Fetch failed: {exc}", 503)
    return JSONResponse(result)


@router.get("/screenshot")
def get_screenshot(url: str = "") -> Response:
    try:
        png = browser.service.screenshot(url)
    except browser.BrowserError as exc:
        return _err(str(exc), exc.status)
    except Exception as exc:  # noqa: BLE001 — surface honestly
        return _err(f"Screenshot failed: {exc}", 503)
    return Response(content=png, media_type="image/png")
