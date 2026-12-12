"""Voice backend routing (spec 003): edge / voicestudio / auto selection.

No network, no models — every engine path is monkeypatched, so these tests
cover the *routing* contract only (which engine is tried, in which order,
with what fallback).
"""

from __future__ import annotations

import numpy as np
import pytest

from walmai import config as wconfig
from walmai import voice


@pytest.fixture()
def calls(monkeypatch):
    """Record which synth/stt engine paths ran, in order."""
    log: list[str] = []

    def make(name: str, ok: bool = True):
        def fn(*a, **kw):
            log.append(name)
            if not ok:
                raise RuntimeError(f"{name} is down")
            return (np.zeros(1600, dtype=np.float32), 16000)

        return fn

    monkeypatch.setattr(voice, "_synth_voicestudio", make("vs"))
    monkeypatch.setattr(voice, "_synth_edge", make("edge"))
    monkeypatch.setattr(voice, "_synth_sapi", make("sapi"))
    return log


def test_config_roundtrip_backend_fields(tmp_path, monkeypatch):
    monkeypatch.setenv("WALMAI_HOME", str(tmp_path / "home"))
    cfg = wconfig.load_config()
    assert cfg.voice.tts_backend == "edge"
    assert cfg.voice.stt_backend == "faster-whisper"
    assert cfg.voice.voicestudio_url == "http://127.0.0.1:3900"
    cfg.voice.tts_backend = "voicestudio"
    cfg.voice.stt_backend = "voicestudio"
    cfg.voice.voicestudio_url = "http://127.0.0.1:4900"
    wconfig.save_config(cfg)
    again = wconfig.load_config()
    assert again.voice.tts_backend == "voicestudio"
    assert again.voice.stt_backend == "voicestudio"
    assert again.voice.voicestudio_url == "http://127.0.0.1:4900"


def test_env_overrides_backend(monkeypatch, calls):
    monkeypatch.setenv("WALMAI_TTS_BACKEND", "voicestudio")
    assert voice.tts_backend_name() == "voicestudio"
    monkeypatch.setenv("WALMAI_STT_BACKEND", "voicestudio")
    assert voice.stt_backend_name() == "voicestudio"


def test_backend_edge_uses_edge_then_sapi(calls, monkeypatch):
    monkeypatch.setenv("WALMAI_TTS_BACKEND", "edge")
    voice.synth("hello")
    assert calls == ["edge"]


def test_backend_voicestudio_falls_back_to_edge(calls, monkeypatch):
    monkeypatch.setenv("WALMAI_TTS_BACKEND", "voicestudio")
    # vs is patched to fail via calls log; re-patch to raise:
    import walmai.voice as v

    def failing_vs(*a, **kw):
        calls.append("vs")
        raise RuntimeError("vs down")

    monkeypatch.setattr(v, "_synth_voicestudio", failing_vs)
    audio, sr = voice.synth("hello")
    assert audio.shape == (1600,)
    assert calls == ["vs", "edge"]


def test_backend_auto_prefers_voicestudio(calls, monkeypatch):
    monkeypatch.setenv("WALMAI_TTS_BACKEND", "auto")
    voice.synth("hello")
    assert calls[0] == "vs"


def test_all_engines_down_raises_last(calls, monkeypatch):
    monkeypatch.setenv("WALMAI_TTS_BACKEND", "voicestudio")
    import walmai.voice as v

    def failing_vs(*a, **kw):
        calls.append("vs")
        raise RuntimeError("vs down")

    def failing_edge(*a, **kw):
        calls.append("edge")
        raise RuntimeError("edge down")

    def failing_sapi(*a, **kw):
        calls.append("sapi")
        raise RuntimeError("sapi down")

    monkeypatch.setattr(v, "_synth_voicestudio", failing_vs)
    monkeypatch.setattr(v, "_synth_edge", failing_edge)
    monkeypatch.setattr(v, "_synth_sapi", failing_sapi)
    with pytest.raises(RuntimeError):
        voice.synth("hello")
    assert calls == ["vs", "edge", "sapi"]


def test_voicestudio_status_unreachable_is_graceful(monkeypatch):
    monkeypatch.setenv("WALMAI_VS_URL", "http://127.0.0.1:1")  # nothing listens
    status = voice.voicestudio_status()
    assert status["reachable"] is False
    assert status["url"] == "http://127.0.0.1:1"


def test_transcribe_routes_to_voicestudio_with_fallback(monkeypatch):
    monkeypatch.setenv("WALMAI_STT_BACKEND", "voicestudio")
    seen: list[str] = []

    def failing_vs(*a, **kw):
        seen.append("vs")
        raise RuntimeError("vs down")

    class FakeModel:
        def transcribe(self, audio, language=None, vad_filter=True):
            seen.append("fw")
            return (iter([]), None)

    monkeypatch.setattr(voice, "_transcribe_voicestudio", failing_vs)
    monkeypatch.setattr(voice, "_WHISPER", FakeModel())
    out = voice.transcribe(np.zeros(160, dtype=np.float32), 16000)
    assert seen == ["vs", "fw"]
    assert out == ""