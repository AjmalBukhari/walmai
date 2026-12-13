"""Browser route tests — WalmAI's own browser (Obscura engine).

Runs against an isolated WALMAI_HOME (conftest), so the engine binary is
never present: every endpoint must report that state truthfully. Network
access is stubbed or avoided entirely.
"""

import base64

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from walmai import browser as browser_mod  # noqa: E402
from walmai.browser import decode_bing_url  # noqa: E402
from walmai.browser_routes import router  # noqa: E402


@pytest.fixture()
def client():
    app = fastapi.FastAPI()
    app.include_router(router)
    return TestClient(app)


# ---------------------------------------------------------------------------
# Honest state without the engine
# ---------------------------------------------------------------------------


def test_status_reports_honest_state(client):
    r = client.get("/v1/walmai/browser/status")
    assert r.status_code == 200
    body = r.json()
    assert body["installed"] is False
    assert body["engine"] == "obscura"
    assert body["download_active"] is False
    assert "obscura" in body["path"]


def test_search_without_engine_fails_honestly(client):
    r = client.post("/v1/walmai/browser/search", json={"query": "hello"})
    assert r.status_code == 503
    body = r.json()
    assert body["error"]
    # The honest message tells the user how to fix it.
    assert "not installed" in body["error"].lower()


def test_fetch_without_engine_fails_honestly(client):
    r = client.post(
        "/v1/walmai/browser/fetch",
        json={"url": "https://example.com", "format": "markdown"},
    )
    assert r.status_code == 503
    assert r.json()["error"]


def test_screenshot_without_engine_fails_honestly(client):
    r = client.get("/v1/walmai/browser/screenshot", params={"url": "https://example.com"})
    assert r.status_code == 503
    assert "error" in r.json()


# ---------------------------------------------------------------------------
# Input validation (before any engine involvement)
# ---------------------------------------------------------------------------


def test_fetch_rejects_non_http_scheme(client):
    r = client.post("/v1/walmai/browser/fetch", json={"url": "javascript:alert(1)"})
    assert r.status_code == 400
    assert "http" in r.json()["error"].lower()


def test_fetch_rejects_empty_query_search(client):
    r = client.post("/v1/walmai/browser/search", json={"query": ""})
    assert r.status_code == 422  # pydantic min_length


def test_fetch_rejects_unknown_format(client):
    r = client.post("/v1/walmai/browser/fetch", json={"url": "https://x.com", "format": "exe"})
    assert r.status_code == 400


# ---------------------------------------------------------------------------
# Bing redirect decoding (pure function)
# ---------------------------------------------------------------------------


def test_decode_bing_url_unwraps_real_target():
    real = "https://en.wikipedia.org/wiki/Aluminium"
    encoded = base64.b64encode(real.encode()).decode().rstrip("=")
    wrapped = f"https://www.bing.com/ck/a?!&&p=abc&u=a1{encoded}&ntb=1"
    assert decode_bing_url(wrapped) == real


def test_decode_bing_url_passthrough_for_plain_urls():
    assert decode_bing_url("https://example.com/page") == "https://example.com/page"


def test_decode_bing_url_fallback_on_garbage():
    garbage = "https://www.bing.com/ck/a?!&&u=a1!!!!not-base64!!!!"
    assert decode_bing_url(garbage) == garbage


def test_decode_bing_url_empty():
    assert decode_bing_url("") == ""


# ---------------------------------------------------------------------------
# Engine download endpoint contract (network stubbed)
# ---------------------------------------------------------------------------


def test_engine_download_endpoint_contract(client, monkeypatch):
    calls = {"n": 0}

    def fake_download():
        calls["n"] += 1

    monkeypatch.setattr(browser_mod.service, "download_engine", fake_download)
    r = client.post("/v1/walmai/browser/engine/download")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body.get("started") is True
    assert calls["n"] == 1
