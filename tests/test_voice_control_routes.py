"""Route tests for the v0.9.0 voice-control surface: conversation mode,
voice engine selection, hotkey customization. The mic is never touched —
``voice.listen_once`` is patched to block, so the conversation thread just
waits and the tests stay deterministic."""

from __future__ import annotations

import threading
import time

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from walmai import conversation  # noqa: E402
from walmai.server_routes import router  # noqa: E402


@pytest.fixture()
def client():
    app = fastapi.FastAPI()
    app.include_router(router)
    return TestClient(app)


@pytest.fixture()
def blocked_mic(monkeypatch):
    """Both listen paths block forever — the loop waits, never opens audio."""
    from walmai import voice

    gate = threading.Event()
    monkeypatch.setattr(voice, "listen_once", lambda language=None: gate.wait(30) or "")
    monkeypatch.setattr(
        voice,
        "listen_stream",
        lambda language=None, on_partial=None, **_kw: gate.wait(30) or "",
    )
    yield gate
    gate.set()
    conversation.stop()


class TestConversationRoutes:
    def test_status_shape(self, client):
        r = client.get("/v1/walmai/conversation/status")
        assert r.status_code == 200
        body = r.json()
        assert body["running"] is False
        assert isinstance(body["recent"], list)

    def test_start_stop_roundtrip(self, client, blocked_mic):
        r = client.post("/v1/walmai/conversation/start", json={"max_minutes": 0})
        assert r.status_code == 200
        assert r.json()["running"] is True
        r2 = client.post("/v1/walmai/conversation/stop")
        assert r2.status_code == 200
        assert r2.json()["running"] is False

    def test_start_validation(self, client):
        r = client.post("/v1/walmai/conversation/start", json={"max_minutes": -1})
        assert r.status_code == 422  # pydantic ge=0 rejects honestly


class TestVoiceEngineRoutes:
    def test_engines_shape(self, client):
        r = client.get("/v1/walmai/voice/engines")
        assert r.status_code == 200
        body = r.json()
        assert body["tts_backend"] in ("edge", "voicestudio", "auto")
        assert body["stt_backend"] in ("faster-whisper", "voicestudio")
        assert "voicestudio" in body
        assert set(body["tts_options"]) == {"edge", "voicestudio", "auto"}

    def test_backend_roundtrip(self, client):
        r = client.post("/v1/walmai/voice/backend", json={"tts_backend": "voicestudio", "stt_backend": "voicestudio"})
        assert r.status_code == 200
        body = r.json()
        assert body["tts_backend"] == "voicestudio"
        assert body["stt_backend"] == "voicestudio"
        # persisted (live read, no restart)
        r2 = client.get("/v1/walmai/voice/engines")
        assert r2.json()["tts_backend"] == "voicestudio"

    def test_backend_rejects_unknown(self, client):
        r = client.post("/v1/walmai/voice/backend", json={"tts_backend": "bogus-engine"})
        assert r.status_code == 400
        assert "bogus-engine" in r.json()["error"]

    def test_backend_rejects_bad_url(self, client):
        r = client.post("/v1/walmai/voice/backend", json={"voicestudio_url": "ftp://nope"})
        assert r.status_code == 400


class TestHotkeyRoutes:
    def test_get_shape(self, client):
        r = client.get("/v1/walmai/hotkey")
        assert r.status_code == 200
        body = r.json()
        assert body["combo"]
        assert body["default"] == "<ctrl>+<alt>+w"

    def test_set_valid_roundtrip(self, client):
        r = client.post("/v1/walmai/hotkey", json={"combo": "<ctrl>+<alt>+f12"})
        assert r.status_code == 200
        assert r.json()["combo"] == "<ctrl>+<alt>+f12"
        body = client.get("/v1/walmai/hotkey").json()
        assert body["configured"] == "<ctrl>+<alt>+f12"

    @pytest.mark.parametrize("combo", ["", "+++", "<ctrl>+", "zzz bogus stuff"])
    def test_set_invalid_rejected(self, client, combo):
        r = client.post("/v1/walmai/hotkey", json={"combo": combo})
        assert r.status_code == 400
        assert r.json().get("error")


class TestInfoSurfaces:
    def test_info_has_conversation_and_hotkey(self, client):
        r = client.get("/v1/walmai/info")
        assert r.status_code == 200
        body = r.json()
        assert body["conversation"]["running"] is False
        assert body["hotkey"]["combo"]