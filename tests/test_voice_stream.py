"""Phase 2 streaming (spec 003): WS TTS/STT routes, routing, pre-warm.

Hermetic — every engine path is monkeypatched, same style as test_voice.py.
"""

from __future__ import annotations

import asyncio

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from walmai import server_routes, voice  # noqa: E402


@pytest.fixture()
def client():
    app = fastapi.FastAPI()
    app.include_router(server_routes.router)
    return TestClient(app)


def _collect(agen):
    async def run():
        return [c async for c in agen]

    return asyncio.run(run())


# ------------------------------------------------------------------ WS /ws/tts


def test_ws_tts_streams_chunks(client, monkeypatch):
    monkeypatch.setenv("WALMAI_TTS_BACKEND", "edge")

    async def fake_stream(text, voice=None):
        for chunk in (b"aaa", b"bbb", b"ccc"):
            yield chunk

    monkeypatch.setattr(voice, "synth_stream", fake_stream)
    with client.websocket_connect("/v1/walmai/ws/tts") as ws:
        ws.send_json({"text": "hello"})
        meta = ws.receive_json()
        assert meta["type"] == "meta"
        assert meta["mime"] == "audio/mpeg"
        assert meta["backend"] == "edge"
        assert [ws.receive_bytes() for _ in range(3)] == [b"aaa", b"bbb", b"ccc"]
        done = ws.receive_json()
        assert done["type"] == "done"
        assert done["chunks"] == 3


def test_ws_tts_raw_text_frame(client, monkeypatch):
    """A bare (non-JSON) text frame is treated as {"text": ...}."""
    monkeypatch.setenv("WALMAI_TTS_BACKEND", "edge")

    async def fake_stream(text, voice=None):
        yield b"x"

    monkeypatch.setattr(voice, "synth_stream", fake_stream)
    with client.websocket_connect("/v1/walmai/ws/tts") as ws:
        ws.send_text("bare text")
        assert ws.receive_json()["type"] == "meta"
        assert ws.receive_bytes() == b"x"
        assert ws.receive_json()["type"] == "done"


def test_ws_tts_empty_text_error(client):
    with client.websocket_connect("/v1/walmai/ws/tts") as ws:
        ws.send_json({"text": "   "})
        msg = ws.receive_json()
        assert msg["type"] == "error"


# ------------------------------------------------------------------ WS /ws/stt


def test_ws_stt_roundtrip(client, monkeypatch):
    monkeypatch.setattr(
        server_routes, "_transcribe_path", lambda path, language=None: "hello world"
    )
    with client.websocket_connect("/v1/walmai/ws/stt") as ws:
        assert ws.receive_json() == {"type": "ready"}
        ws.send_bytes(b"RIFF\x00\x00\x00\x00WAVEfake")
        ws.send_json({"type": "end"})
        msg = ws.receive_json()
        assert msg["type"] == "text"
        assert msg["text"] == "hello world"


def test_ws_stt_language_hint(client, monkeypatch):
    seen: dict = {}

    def fake(path, language=None):
        seen["language"] = language
        return "namaste"

    monkeypatch.setattr(server_routes, "_transcribe_path", fake)
    with client.websocket_connect("/v1/walmai/ws/stt") as ws:
        ws.receive_json()  # ready
        ws.send_bytes(b"fake-audio-bytes")
        ws.send_json({"type": "end", "language": "hi"})
        assert ws.receive_json()["text"] == "namaste"
    assert seen["language"] == "hi"


def test_ws_stt_empty_input(client, monkeypatch):
    monkeypatch.setattr(
        server_routes, "_transcribe_path", lambda path, language=None: "should not run"
    )
    with client.websocket_connect("/v1/walmai/ws/stt") as ws:
        ws.receive_json()  # ready
        ws.send_json({"type": "end"})
        msg = ws.receive_json()
        assert msg["type"] == "text"
        assert msg["text"] == ""


# ------------------------------------------------------- routing + pre-warm


def test_stream_mime_mapping():
    assert voice.stream_mime("voicestudio") == "audio/wav"
    assert voice.stream_mime("edge") == "audio/mpeg"


def test_synth_stream_edge_backend(monkeypatch):
    async def vs_fail(text, voice=None):
        raise RuntimeError("vs down")
        yield  # pragma: no cover — makes this an async generator

    async def edge_ok(text, voice=None):
        for b in (b"e1", b"e2"):
            yield b

    monkeypatch.setenv("WALMAI_TTS_BACKEND", "edge")
    monkeypatch.setattr(voice, "synth_voicestudio_stream", vs_fail)
    monkeypatch.setattr(voice, "synth_edge_stream", edge_ok)
    assert _collect(voice.synth_stream("t")) == [b"e1", b"e2"]


def test_synth_stream_voicestudio_preferred(monkeypatch):
    calls: list = []

    async def vs_ok(text, voice=None):
        calls.append("vs")
        yield b"v1"

    async def edge_ok(text, voice=None):
        calls.append("edge")
        yield b"e1"

    monkeypatch.setenv("WALMAI_TTS_BACKEND", "voicestudio")
    monkeypatch.setattr(voice, "synth_voicestudio_stream", vs_ok)
    monkeypatch.setattr(voice, "synth_edge_stream", edge_ok)
    assert _collect(voice.synth_stream("t")) == [b"v1"]
    assert calls == ["vs"]  # no fallback needed


def test_synth_stream_falls_back_to_edge(monkeypatch):
    async def vs_fail(text, voice=None):
        raise RuntimeError("down")
        yield  # pragma: no cover

    async def edge_ok(text, voice=None):
        yield b"e"

    monkeypatch.setenv("WALMAI_TTS_BACKEND", "auto")
    monkeypatch.setattr(voice, "synth_voicestudio_stream", vs_fail)
    monkeypatch.setattr(voice, "synth_edge_stream", edge_ok)
    assert _collect(voice.synth_stream("t")) == [b"e"]


def test_prewarm_swallows_errors(monkeypatch):
    def boom():
        raise RuntimeError("no models on this box")

    monkeypatch.setattr(voice, "get_stt", boom)
    voice.prewarm()  # must never raise