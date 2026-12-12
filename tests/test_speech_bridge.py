"""Speech bridge: WalmAI voice behind OpenUltron's /v1/speech contract.

Covers the adapter contract (synthesize/transcribe/health/last_error) and,
when OpenUltron is importable, the real routes end-to-end via TestClient.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import numpy as np
import pytest

from walmai import speech_bridge, ultron_mount, voice
from walmai.speech_bridge import WalmSpeechBackend, _speed_to_rate, wire


def test_speed_to_rate_mapping():
    assert _speed_to_rate(1.0) is None
    assert _speed_to_rate(None) is None
    assert _speed_to_rate(1.25) == "+25%"
    assert _speed_to_rate(0.75) == "-25%"


def test_synthesize_returns_wav_and_maps_speed(monkeypatch):
    seen: dict = {}

    def fake_synth(text, voice=None, rate=None, pitch=None):
        seen["rate"] = rate
        return np.zeros(1600, dtype=np.float32), 16000

    monkeypatch.setattr(voice, "synth", fake_synth)
    b = WalmSpeechBackend()
    r = b.synthesize("hello", speed=1.0)
    assert r.audio[:4] == b"RIFF"
    assert r.sample_rate == 16000
    assert seen["rate"] is None
    r2 = b.synthesize("hello", speed=1.5)
    assert seen["rate"] == "+50%"
    assert r2.audio[:4] == b"RIFF"


def test_synthesize_records_error(monkeypatch):
    def boom(text, voice=None, rate=None, pitch=None):
        raise RuntimeError("no voice on this box")

    monkeypatch.setattr(voice, "synth", boom)
    b = WalmSpeechBackend()
    with pytest.raises(RuntimeError):
        b.synthesize("hi")
    assert "no voice on this box" in b.last_error()


class _FakeModel:
    def transcribe(self, path, language=None, vad_filter=False):
        seg = SimpleNamespace(text="  hello world  ", avg_logprob=-0.5)
        info = SimpleNamespace(language="en")
        return [seg], info


def test_transcribe_roundtrip(monkeypatch):
    monkeypatch.setattr(voice, "get_stt", lambda: _FakeModel())
    wav = voice.wav_bytes(np.zeros(16000, dtype=np.float32), 16000)
    b = WalmSpeechBackend()
    r = b.transcribe(wav, format="wav", language=None)
    assert r.text == "hello world"
    assert r.language == "en"
    assert r.confidence is not None and 0.0 <= r.confidence <= 1.0
    assert r.duration_seconds == pytest.approx(1.0, abs=0.05)


def test_transcribe_undecodable_duration_is_zero(monkeypatch):
    monkeypatch.setattr(voice, "get_stt", lambda: _FakeModel())
    b = WalmSpeechBackend()
    r = b.transcribe(b"not-audio-at-all", format="webm")
    assert r.text == "hello world"
    assert r.duration_seconds == 0.0


def test_health_nt_floor(monkeypatch):
    monkeypatch.setattr(os, "name", "nt", raising=False)
    assert WalmSpeechBackend().health() is True


def test_health_posix_depends_on_chain(monkeypatch):
    monkeypatch.setattr(os, "name", "posix", raising=False)
    monkeypatch.setenv("WALMAI_TTS_BACKEND", "voicestudio")
    b = WalmSpeechBackend()
    monkeypatch.setattr(voice, "voicestudio_status", lambda: {"reachable": True})
    assert b.health() is True
    monkeypatch.setattr(voice, "voicestudio_status", lambda: {"reachable": False})
    assert b.health() is False  # no SAPI floor off-Windows, service down
    monkeypatch.setenv("WALMAI_TTS_BACKEND", "edge")
    assert b.health() is True  # edge chain trusted; real errors surface on synth


def test_wire_sets_app_state():
    app = SimpleNamespace(state=SimpleNamespace())
    b = wire(app)
    assert app.state.speech_backend is b
    assert app.state.tts_backend is b
    assert app.state.tts_resolved is True


# ---------------------------------------------------------------------------
# End-to-end through OpenUltron's real speech routes (when importable)
# ---------------------------------------------------------------------------

ultron_mount.ensure_on_path()
_api_routes = pytest.importorskip("ultron.server.api_routes", reason="OpenUltron not importable")
fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402


def _fake_ultron_config():
    # voice_preferences reads .speech.{tts_backend,voice_id,voice_speed}
    return SimpleNamespace(
        speech=SimpleNamespace(tts_backend="walmai", voice_id="", voice_speed=1.0)
    )


@pytest.fixture()
def speech_client():
    app = fastapi.FastAPI()
    app.include_router(_api_routes.speech_router)
    speech_bridge.wire(app)
    app.state.config = _fake_ultron_config()
    return TestClient(app)


def test_e2e_speech_health(speech_client):
    r = speech_client.get("/v1/speech/health")
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is True  # win32 SAPI floor on this box
    assert body["backend"] == "walmai"


def test_e2e_tts_health(speech_client):
    r = speech_client.get("/v1/speech/tts/health")
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is True
    assert body["backend"] == "walmai"


def test_e2e_synthesize_route(speech_client, monkeypatch):
    def fake_synth(text, voice=None, rate=None, pitch=None):
        return np.zeros(800, dtype=np.float32), 16000

    monkeypatch.setattr(voice, "synth", fake_synth)
    r = speech_client.post("/v1/speech/synthesize", json={"text": "hello"})
    assert r.status_code == 200
    assert r.content[:4] == b"RIFF"
    assert r.headers["x-sample-rate"] == "16000"


def test_e2e_transcribe_route(speech_client, monkeypatch):
    monkeypatch.setattr(voice, "get_stt", lambda: _FakeModel())
    wav = voice.wav_bytes(np.zeros(8000, dtype=np.float32), 16000)
    r = speech_client.post(
        "/v1/speech/transcribe", files={"file": ("a.wav", wav, "audio/wav")}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["text"] == "hello world"
    assert body["language"] == "en"