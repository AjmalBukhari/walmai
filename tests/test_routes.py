"""API route tests — the WalmAI router standalone (no inference engine needed)."""

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from walmai.server_routes import router  # noqa: E402


@pytest.fixture()
def client():
    app = fastapi.FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_name_get_default(client):
    r = client.get("/v1/walmai/name")
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "WalmAI"
    assert body["is_set"] is False


def test_name_post_sets_branding(client):
    r = client.post("/v1/walmai/name", json={"name": "Jarivs"})
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "Jarivs"
    assert body["is_set"] is True
    assert "Jarivs" in body["branding"]["greeting"]
    # persisted
    r2 = client.get("/v1/walmai/name")
    assert r2.json()["name"] == "Jarivs"
    assert r2.json()["is_set"] is True


def test_name_post_invalid(client):
    r = client.post("/v1/walmai/name", json={"name": "!!!"})
    assert r.status_code == 400
    assert "error" in r.json()


def test_branding_endpoint(client):
    client.post("/v1/walmai/name", json={"name": "Friday"})
    r = client.get("/v1/walmai/branding")
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "Friday"
    assert "Friday" in body["app_title"]
    assert "version" in body


def test_info_endpoint(client):
    r = client.get("/v1/walmai/info")
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "WalmAI"
    assert "version" in body
    assert "wake_word" in body


def test_wake_status(client):
    r = client.get("/v1/walmai/wake/status")
    assert r.status_code == 200
    assert "available" in r.json()
