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


# --------------------------------------------------------------- identity


def test_identity_get_defaults(client):
    r = client.get("/v1/walmai/identity")
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "WalmAI"
    assert body["name_is_default"] is True
    assert body["is_setup"] is False
    assert body["theme"] == "dark"
    assert 0.5 <= body["speed"] <= 2.0


def test_identity_post_full_slice(client):
    r = client.post(
        "/v1/walmai/identity",
        json={"name": "Nova", "voice_id": "en-GB-SoniaNeural", "language": "en-GB", "speed": 1.1, "theme": "light"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "Nova"
    assert body["name_is_default"] is False
    assert body["is_setup"] is True
    assert body["voice"] == "en-GB-SoniaNeural"
    assert body["language"] == "en-GB"
    assert abs(body["speed"] - 1.1) < 0.02
    assert body["theme"] == "light"
    # persisted across requests
    body2 = client.get("/v1/walmai/identity").json()
    assert body2["name"] == "Nova"
    assert body2["theme"] == "light"


def test_identity_post_partial_keeps_rest(client):
    client.post("/v1/walmai/identity", json={"name": "Aura", "speed": 0.8})
    r = client.post("/v1/walmai/identity", json={"language": "hi-IN"})
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "Aura"  # kept
    assert abs(body["speed"] - 0.8) < 0.02  # kept
    assert body["language"] == "hi-IN"  # updated


def test_identity_post_invalid_name(client):
    r = client.post("/v1/walmai/identity", json={"name": "!!!"})
    assert r.status_code == 400
    assert "error" in r.json()


def test_identity_post_invalid_theme_ignored(client):
    r = client.post("/v1/walmai/identity", json={"theme": "neon"})
    assert r.status_code == 200
    assert r.json()["theme"] == "dark"  # unchanged


def test_voices_endpoint_never_raises(client):
    # Offline-safe by contract: 200 with a source label, whatever the network does.
    r = client.get("/v1/walmai/voices")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body["voices"], list)
    assert body["source"] in ("edge", "cache", "none")


def test_voices_locale_filter(client, monkeypatch):
    from walmai import voice as voice_mod

    fake = [
        {"id": "en-US-ChristopherNeural", "locale": "en-US", "gender": "Male"},
        {"id": "hi-IN-MadhurNeural", "locale": "hi-IN", "gender": "Male"},
        {"id": "en-GB-RyanNeural", "locale": "en-GB", "gender": "Male"},
    ]
    monkeypatch.setattr(voice_mod, "list_tts_voices", lambda: (fake, "cache"))
    r = client.get("/v1/walmai/voices")
    assert r.json()["total"] == 3
    r2 = client.get("/v1/walmai/voices", params={"locale": "en-"})
    assert r2.json()["total"] == 2
    r3 = client.get("/v1/walmai/voices", params={"locale": "hi-IN"})
    assert r3.json()["total"] == 1
    assert r3.json()["voices"][0]["id"] == "hi-IN-MadhurNeural"


# ---------------------------------------------------------------- files


def test_upload_list_get_delete_roundtrip(client):
    r = client.post("/v1/walmai/upload", files={"file": ("hello.txt", b"namaste dunia", "text/plain")})
    assert r.status_code == 200
    meta = r.json()
    fid = meta["id"]
    assert len(fid) == 12
    assert meta["name"] == "hello.txt"
    assert meta["size"] == len(b"namaste dunia")

    r2 = client.get("/v1/walmai/files")
    assert r2.status_code == 200
    assert any(f["id"] == fid for f in r2.json()["files"])

    r3 = client.get(f"/v1/walmai/files/{fid}")
    assert r3.status_code == 200
    assert r3.content == b"namaste dunia"
    assert r3.headers["content-type"].startswith("text/plain")

    r4 = client.delete(f"/v1/walmai/files/{fid}")
    assert r4.status_code == 200
    assert client.get(f"/v1/walmai/files/{fid}").status_code == 404


def test_upload_rejects_empty(client):
    r = client.post("/v1/walmai/upload", files={"file": ("empty.txt", b"", "text/plain")})
    assert r.status_code == 400


def test_file_endpoints_reject_bad_ids(client):
    assert client.get("/v1/walmai/files/zzz-invalid").status_code == 404
    assert client.delete("/v1/walmai/files/../../evil").status_code in (400, 404)
