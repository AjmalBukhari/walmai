"""Turbo voice + language practice (v0.17.0) — tenmin-grade real-time tests.

* sentence splitting (the streaming-TTS pipeline's unit of work),
* speak_fast: every sentence synthesized + played through the stream,
  interrupt() halts the active player,
* listen_stream: live partials while talking, authoritative final pass,
  partial fallback on a clipped ending, pronunciation feedback hook,
  pure silence never reaching whisper,
* practice mode: tutor overlay, VOCAB card parsing, explicit stop reason,
* the /practice/* + /live/screenshot routes (mic never touched).
"""

from __future__ import annotations

import time

import numpy as np
import pytest

from walmai import conversation, voice


# ---------------------------------------------------------------- sentence split


class TestSplitSentences:
    def test_basic_sentences(self):
        out = voice._split_sentences("Hello there. General kenobi! Ready? Yes.")
        assert out == ["Hello there.", "General kenobi!", "Ready?", "Yes."]

    def test_ellipsis_and_danda_are_boundaries(self):
        out = voice._split_sentences("wait… more. वहाँ जाए।")
        assert len(out) == 3

    def test_long_unpunctuation_hard_split(self):
        text = "word " * 120  # ~600 chars, no sentence enders
        out = voice._split_sentences(text, max_chars=220)
        assert len(out) > 1
        assert all(len(s) <= 220 for s in out)
        assert " ".join(out).split() == text.split()  # no words lost

    def test_empty(self):
        assert voice._split_sentences("") == []
        assert voice._split_sentences("   ") == []


# ---------------------------------------------------------------- speak_fast


class _FakeStream:
    instances: list = []

    def __init__(self, **kw):
        self.kw = kw
        self.started = self.aborted = self.closed = False
        _FakeStream.instances.append(self)

    def start(self):
        self.started = True

    def abort(self):
        self.aborted = True

    def close(self):
        self.closed = True


@pytest.fixture
def fake_audio(monkeypatch):
    """No network, no sound device: fake MP3 bytes + decoder + OutputStream."""
    import sounddevice
    import soundfile

    _FakeStream.instances.clear()
    monkeypatch.setattr(sounddevice, "OutputStream", _FakeStream)
    monkeypatch.setattr(
        soundfile, "read", lambda _fh, dtype="float32": (np.zeros(2400, dtype=np.float32), 24000)
    )
    monkeypatch.setattr(voice, "_synth_edge_mp3", lambda text: b"FAKE-MP3")
    pushed: list = []
    monkeypatch.setattr(
        voice._StreamPlayer, "push", lambda self, audio, sr: pushed.append((len(audio), sr))
    )
    # The fake stream never runs the device callback, so drain detection
    # cannot fire — the wait is stubbed; pushes are asserted instead.
    monkeypatch.setattr(voice._StreamPlayer, "wait_done", lambda self, timeout=600.0: True)
    return pushed


class TestSpeakFast:
    def test_every_sentence_reaches_the_player(self, fake_audio):
        text = "First one. Second one! Third?"
        voice.speak_fast(text, blocking=True)
        time.sleep(0.5)  # let the producer thread finish its fakes
        assert len(fake_audio) == 3
        assert all(sr == 24000 for _n, sr in fake_audio)
        assert _FakeStream.instances and _FakeStream.instances[0].started

    def test_empty_text_is_a_noop(self, fake_audio):
        voice.speak_fast("", blocking=True)
        voice.speak_fast("   ", blocking=True)
        time.sleep(0.2)
        assert fake_audio == []
        assert _FakeStream.instances == []

    def test_engine_failure_falls_back_per_sentence(self, fake_audio, monkeypatch):
        def boom(_text):
            raise RuntimeError("edge offline")

        monkeypatch.setattr(voice, "_synth_edge_mp3", boom)
        called: list = []

        def fake_synth(text, voice=None, **kw):
            called.append(text)
            return np.zeros(240, dtype=np.float32), 22050

        monkeypatch.setattr(voice, "synth", fake_synth)
        voice.speak_fast("One. Two.", blocking=True)
        time.sleep(0.5)
        assert called == ["One.", "Two."]
        assert len(fake_audio) == 2

    def test_interrupt_stops_the_active_player(self, monkeypatch):
        player = voice._StreamPlayer()
        player.push(np.zeros(10, dtype=np.float32), 24000)
        with voice._active_player_lock:
            voice._active_player = player
        try:
            voice.interrupt()
            assert player._stopped.is_set()
        finally:
            with voice._active_player_lock:
                voice._active_player = None

    def test_player_stop_drains_the_queue(self):
        player = voice._StreamPlayer()
        player.push(np.zeros(10, dtype=np.float32), 24000)
        player.stop()
        import queue as _q

        with pytest.raises(_q.Empty):
            player._buf.get_nowait()


# ---------------------------------------------------------------- listen_stream


class TestListenStream:
    def test_partials_while_talking_then_authoritative_final(self, monkeypatch):
        from walmai import voice as v

        blocks: list = []

        def fake_capture(max_seconds=15.0, on_block=None, **_kw):
            # feed the partial worker a few voiced blocks while "talking"
            for _ in range(4):
                if on_block is not None:
                    on_block(np.full(160, 6000, dtype=np.int16))
                time.sleep(0.06)
            return np.full(1600, 0.2, dtype=np.float32), 16000

        calls: list = []

        def fake_transcribe(audio, sr, language=None):
            calls.append(len(audio))
            # capture never exceeds 4x160=640 samples; the final pass is 1600
            return "partial text" if len(audio) < 700 else "FINAL TEXT"

        monkeypatch.setattr(v, "_capture", fake_capture)
        monkeypatch.setattr(v, "transcribe", fake_transcribe)
        partials: list = []
        out = v.listen_stream(
            language="english", on_partial=partials.append, partial_interval=0.05
        )
        assert out == "FINAL TEXT"  # the full pass stays authoritative
        assert partials, "live partials must fire while the user talks"
        assert all(p == "partial text" for p in partials)

    def test_clipped_ending_falls_back_to_last_partial(self, monkeypatch):
        from walmai import voice as v

        def fake_capture(max_seconds=15.0, on_block=None, **_kw):
            if on_block is not None:
                on_block(np.full(160, 6000, dtype=np.int16))
            time.sleep(0.15)
            return np.full(1600, 0.2, dtype=np.float32), 16000

        def fake_transcribe(audio, sr, language=None):
            return "half sentence" if len(audio) < 500 else ""

        monkeypatch.setattr(v, "_capture", fake_capture)
        monkeypatch.setattr(v, "transcribe", fake_transcribe)
        out = v.listen_stream(partial_interval=0.05)
        assert out == "half sentence"

    def test_pure_silence_never_reaches_whisper(self, monkeypatch):
        from walmai import voice as v

        def fake_capture(max_seconds=15.0, on_block=None, **_kw):
            return np.zeros(1600, dtype=np.float32), 16000

        def boom(*_a, **_k):
            raise AssertionError("transcribe must not run on pure silence")

        monkeypatch.setattr(v, "_capture", fake_capture)
        monkeypatch.setattr(v, "transcribe", boom)
        assert v.listen_stream() == ""

    def test_feedback_hook_fills_low_confidence_words(self, monkeypatch):
        from walmai import voice as v

        def fake_capture(max_seconds=15.0, on_block=None, **_kw):
            return np.full(1600, 0.2, dtype=np.float32), 16000

        monkeypatch.setattr(v, "_capture", fake_capture)
        monkeypatch.setattr(v, "transcribe", lambda audio, sr, language=None: "hola")
        feedback: list = []
        monkeypatch.setattr(
            v, "pronunciation_feedback", lambda audio, sr, language=None: [{"word": "hola", "confidence": 0.31}]
        )
        out = v.listen_stream(feedback=feedback)
        assert out == "hola"
        assert feedback == [{"word": "hola", "confidence": 0.31}]


# ---------------------------------------------------------------- practice mode


class TestPractice:
    def test_vocab_marker_becomes_a_card_never_spoken(self):
        reply = "Buenos días! VOCAB: hola — hello — used as a greeting"
        spoken, card = conversation._parse_vocab(reply)
        assert "VOCAB" not in spoken
        assert card is not None
        assert card["kind"] == "vocab"
        assert card["title"] == "hola"
        assert card["body"] == "hello — used as a greeting"

    def test_no_marker_no_card(self):
        spoken, card = conversation._parse_vocab("Just a normal reply.")
        assert spoken == "Just a normal reply."
        assert card is None

    def test_overlay_only_in_practice(self):
        with conversation._lock:
            conversation._state["practice"] = None
        assert conversation._practice_overlay("hola") == "hola"
        with conversation._lock:
            conversation._state["practice"] = {
                "language": "spanish",
                "level": "a2",
                "topic": "food",
            }
        try:
            out = conversation._practice_overlay("hola")
            assert "hola" in out
            assert "tutor" in out.lower()
            assert "spanish" in out
            assert "VOCAB" in out
        finally:
            with conversation._lock:
                conversation._state["practice"] = None

    def test_practice_requires_a_language(self):
        with pytest.raises(ValueError):
            conversation.start_practice("  ")

    def test_start_and_explicit_stop(self, monkeypatch):
        # mic never touched: the fake returns instantly, the loop spins on
        # empty utterances until the test stops it.
        monkeypatch.setattr(
            voice, "listen_stream", lambda language=None, on_partial=None, **_kw: ""
        )
        st = conversation.start_practice("spanish", level="a2", topic="food", max_minutes=0)
        try:
            assert st["running"]
            assert st["practice"]["language"] == "spanish"
            assert st["practice"]["level"] == "a2"
        finally:
            stopped = conversation.stop_practice()
        assert stopped["practice"] is None
        assert stopped["stopped_reason"] == "practice ended"
        assert conversation.is_explicit_stop("practice ended")

    def test_status_exposes_live_feed_fields(self):
        st = conversation.status()
        assert "partial" in st
        assert "visual" in st
        assert "practice" in st


# ---------------------------------------------------------------- routes


class TestPracticeRoutes:
    @pytest.fixture()
    def client(self, monkeypatch, tmp_path):
        fastapi = pytest.importorskip("fastapi")
        from fastapi.testclient import TestClient

        from walmai.server_routes import router

        # deterministic, mic-free loop + isolated state dir for the screenshot
        monkeypatch.setattr(
            voice, "listen_stream", lambda language=None, on_partial=None, **_kw: ""
        )
        import walmai.config as wcfg

        monkeypatch.setattr(wcfg, "state_dir", lambda: tmp_path)
        app = fastapi.FastAPI()
        app.include_router(router)
        yield TestClient(app)
        conversation.stop()

    def test_practice_roundtrip(self, client):
        r = client.post(
            "/v1/walmai/practice/start",
            json={"language": "spanish", "level": "a2", "topic": "food"},
        )
        assert r.status_code == 200
        assert r.json()["running"] is True
        s = client.get("/v1/walmai/practice/status").json()
        assert s["active"] is True
        assert s["practice"]["language"] == "spanish"
        r2 = client.post("/v1/walmai/practice/stop")
        assert r2.status_code == 200
        assert r2.json()["stopped_reason"] == "practice ended"

    def test_practice_rejects_empty_language(self, client):
        r = client.post("/v1/walmai/practice/start", json={"language": ""})
        assert r.status_code == 422

    def test_live_screenshot_404_without_a_capture(self, client):
        r = client.get("/v1/walmai/live/screenshot")
        assert r.status_code == 404
