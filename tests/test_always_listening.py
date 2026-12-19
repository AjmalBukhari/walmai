"""Always-listening (v0.16.0) — the voice-first overlay experience:

* the orb's home geometry — top-centre default + drag-to-move clamping
  (pure arithmetic),
* the always-listening watchdog decision (pure logic),
* voice turns riding the server's chat pipeline (agent tools execute, rolling
  history gives follow-ups and spoken confirmations their context),
* whisper never seeing pure silence (no hallucinated "commands"),
* wake-word activation answering through the same pipeline.

Every mic/engine/HTTP interaction is faked — no audio hardware needed.
"""

from __future__ import annotations

import time

import numpy as np
import pytest

from walmai import conversation
from walmai.conversation import attach_server, ask_engine


# ---------------------------------------------------------------- orb geometry


class TestOrbTopCenter:
    def test_centred_on_a_single_screen(self):
        from walmai.orb_widget import top_center_pos

        x, y = top_center_pos(96, 0, 0, 1920)
        assert (x, y) == ((1920 - 96) // 2, 14)

    def test_virtual_screen_origin_offset(self):
        from walmai.orb_widget import top_center_pos

        # a secondary monitor to the LEFT/ABOVE: virtual origin goes negative
        x, y = top_center_pos(96, -1920, -200, 3840)
        assert x == -1920 + (3840 - 96) // 2
        assert y == -200 + 14

    def test_degenerate_rect_clamps_to_origin(self):
        from walmai.orb_widget import top_center_pos

        # a rect narrower than the orb must never push it off-screen left
        x, _ = top_center_pos(200, 50, 0, 100)
        assert x == 50

    def test_custom_margin(self):
        from walmai.orb_widget import top_center_pos

        assert top_center_pos(96, 0, 0, 1920, margin=40)[1] == 40


class TestOrbDrag:
    """Draggable orb (v0.17.3): the click/drag split and the on-screen
    clamp are pure arithmetic — no display needed to lock them in."""

    def test_click_vs_drag_threshold(self):
        from walmai.orb_widget import exceeded_drag_threshold

        # small jitters stay clicks (sum <= 4 px) ...
        assert not exceeded_drag_threshold(0, 0)
        assert not exceeded_drag_threshold(2, 2)
        # ... deliberate motion is a drag
        assert exceeded_drag_threshold(5, 0)
        assert exceeded_drag_threshold(3, 3)
        assert exceeded_drag_threshold(-4, -1)  # negative offsets count too

    def test_clamp_keeps_orb_on_screen(self):
        from walmai.orb_widget import clamp_pos

        # inside the rect: untouched
        assert clamp_pos(500, 100, 96, 125, 0, 0, 1920, 1080) == (500, 100)
        # dragged off the right/bottom edge: snapped back inside (with margin)
        x, y = clamp_pos(5000, 5000, 96, 125, 0, 0, 1920, 1080)
        assert (x, y) == (1920 - 96 - 8, 1080 - 125 - 8)
        # dragged off the top/left edge
        assert clamp_pos(-500, -500, 96, 125, 0, 0, 1920, 1080) == (8, 8)

    def test_clamp_respects_secondary_monitor_origin(self):
        from walmai.orb_widget import clamp_pos

        # monitor to the LEFT/ABOVE: virtual origin goes negative
        x, y = clamp_pos(-2000, -300, 96, 125, -1920, -200, 3840, 1280)
        assert x >= -1920 + 8
        assert y >= -200 + 8

    def test_clamp_oversized_window_pins_to_edge(self):
        from walmai.orb_widget import clamp_pos

        # window bigger than the screen: pins to the leading edge, never inverts
        assert clamp_pos(9999, 9999, 2000, 2000, 0, 0, 1920, 1080) == (8, 8)

    def test_position_roundtrip(self, tmp_path, monkeypatch):
        from walmai import orb_widget

        monkeypatch.setenv("WALMAI_HOME", str(tmp_path))
        assert orb_widget.load_orb_pos() is None  # no file yet => top-centre home
        orb_widget.save_orb_pos(123, -456)
        assert orb_widget.load_orb_pos() == (123, -456)  # survives a restart
        orb_widget.delete_orb_pos()
        assert orb_widget.load_orb_pos() is None  # reset works

    def test_corrupt_position_file_is_ignored(self, tmp_path, monkeypatch):
        from walmai import orb_widget

        monkeypatch.setenv("WALMAI_HOME", str(tmp_path))
        (tmp_path / "orb-pos.json").write_text("not json", encoding="utf-8")
        assert orb_widget.load_orb_pos() is None  # corrupt => default home


# ---------------------------------------------------------------- config


class TestConfig:
    def test_always_listening_defaults_on(self):
        from walmai.config import DesktopConfig

        assert DesktopConfig().always_listening is True


# ---------------------------------------------------------------- watchdog


class TestListenDecision:
    @pytest.mark.parametrize(
        "always_on,running,reason,owned,expected",
        [
            (True, False, "", False, "start"),  # boot: loop not up yet
            (True, False, "microphone failed 5x: x", False, "start"),  # failure: recover
            (True, False, "stopped by user", False, "none"),  # deliberate: respect
            (True, False, "stop phrase heard", False, "none"),  # deliberate: respect
            (True, False, "time limit reached", False, "none"),  # deliberate: respect
            (True, True, "", True, "none"),  # running: hands off
            (False, True, "", True, "stop"),  # turned off: stop what WE started
            (False, True, "", False, "none"),  # user-managed loop: never kill
            (False, False, "", False, "none"),
        ],
    )
    def test_decisions(self, always_on, running, reason, owned, expected):
        from walmai.desktop import _listen_decision

        assert _listen_decision(always_on, running, reason, owned) == expected


# ---------------------------------------------------------------- ask_engine


class _FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = text

    def json(self):
        return self._payload


def _chat_payload(content: str) -> dict:
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


class TestAskEngine:
    def test_no_port_no_bridge_raises(self, monkeypatch):
        from walmai import automation

        monkeypatch.setattr(automation, "bridge", type("B", (), {"ready": False})())
        attach_server(None)
        with pytest.raises(RuntimeError, match="bridge not initialised"):
            ask_engine("hello")

    def test_no_port_uses_bridge(self, monkeypatch):
        from walmai import automation

        asked: list[str] = []

        class B:
            ready = True

            def ask(self, q, **_):
                asked.append(q)
                return "bridge says hi"

        monkeypatch.setattr(automation, "bridge", B())
        attach_server(None)
        assert ask_engine("hello") == "bridge says hi"
        assert asked == ["hello"]

    def test_port_uses_server_chat_pipeline(self, monkeypatch):
        import httpx

        seen: dict = {}

        def fake_post(url, json=None, headers=None, timeout=None):
            seen["url"] = url
            seen["json"] = json
            seen["headers"] = headers or {}
            return _FakeResponse(200, _chat_payload("opened notepad for you"))

        monkeypatch.setattr(httpx, "post", fake_post)
        attach_server(8123)
        out = ask_engine("open notepad")
        assert out == "opened notepad for you"
        assert seen["url"] == "http://127.0.0.1:8123/v1/chat/completions"
        body = seen["json"]
        assert body["stream"] is False
        assert body["messages"][-1] == {"role": "user", "content": "open notepad"}

    def test_history_gives_followups_context(self, monkeypatch):
        """The confirm-by-voice pattern: the previous exchange rides along as
        context, so a bare 'yes do it' after a question still means something."""
        import httpx

        bodies: list = []

        def fake_post(url, json=None, headers=None, timeout=None):
            bodies.append(json["messages"])
            last = json["messages"][-1]["content"]
            return _FakeResponse(200, _chat_payload(f"echo: {last}"))

        monkeypatch.setattr(httpx, "post", fake_post)
        attach_server(8123)
        conversation._history.clear()
        conversation._history.append({"role": "user", "content": "turn one"})
        conversation._history.append({"role": "assistant", "content": "echo: turn one"})
        ask_engine("turn two")
        sent = bodies[0]
        assert sent[0] == {"role": "user", "content": "turn one"}
        assert sent[1] == {"role": "assistant", "content": "echo: turn one"}
        assert sent[-1] == {"role": "user", "content": "turn two"}

    def test_http_error_is_honest(self, monkeypatch):
        import httpx

        def fake_post(url, json=None, headers=None, timeout=None):
            return _FakeResponse(
                503, {"detail": "WalmAI booted without a reachable inference engine"}
            )

        monkeypatch.setattr(httpx, "post", fake_post)
        attach_server(8123)
        with pytest.raises(RuntimeError, match="chat HTTP 503"):
            ask_engine("hello")

    def test_unreachable_server_is_honest(self, monkeypatch):
        import httpx

        def boom(*_a, **_k):
            raise ConnectionError("refused")

        monkeypatch.setattr(httpx, "post", boom)
        attach_server(9)
        with pytest.raises(RuntimeError, match="server chat unreachable"):
            ask_engine("hello")

    def test_bearer_header_when_key_set(self, monkeypatch):
        import httpx

        seen: dict = {}

        def fake_post(url, json=None, headers=None, timeout=None):
            seen["headers"] = headers or {}
            return _FakeResponse(200, _chat_payload("ok"))

        monkeypatch.setattr(httpx, "post", fake_post)
        monkeypatch.setenv("OPENJARVIS_API_KEY", "secret123")
        attach_server(8123)
        ask_engine("hi")
        assert seen["headers"].get("Authorization") == "Bearer secret123"

    def test_attach_detach(self):
        attach_server(8123)
        assert conversation._server_port == 8123
        attach_server(None)
        assert conversation._server_port is None


# ---------------------------------------------------------------- loop integration


class TestLoopIntegration:
    def test_voice_turns_ride_the_chat_pipeline_with_context(self, monkeypatch):
        """End-to-end (faked mic + faked HTTP): two spoken turns, the second
        one carrying the first as context; the answers are spoken aloud."""
        from walmai import voice

        script = ["open notepad", "yes do it", "goodbye"]
        spoken: list[str] = []

        def fake_listen(language=None, on_partial=None, **_kw):
            item = script.pop(0) if script else ""
            if on_partial and item:
                on_partial(item)
            return item

        monkeypatch.setattr(voice, "listen_stream", fake_listen)
        monkeypatch.setattr(
            voice, "speak_fast", lambda text, blocking=True: spoken.append(text)
        )

        import httpx

        bodies: list = []

        def fake_post(url, json=None, headers=None, timeout=None):
            bodies.append(json["messages"])
            last = json["messages"][-1]["content"]
            return _FakeResponse(200, _chat_payload(f"did it: {last}"))

        monkeypatch.setattr(httpx, "post", fake_post)
        attach_server(8123)
        conversation._history.clear()

        st = conversation.start(max_minutes=0)
        assert st["running"]
        deadline = time.time() + 10
        while time.time() < deadline and conversation.status()["running"]:
            time.sleep(0.05)
        st = conversation.status()
        assert not st["running"]
        assert st["stopped_reason"] == "stop phrase heard"
        # turn 2 went out WITH turn 1 as context (spoken confirmations work)
        assert len(bodies) >= 2
        assert bodies[1][0] == {"role": "user", "content": "open notepad"}
        assert bodies[1][1]["role"] == "assistant"
        assert bodies[1][-1] == {"role": "user", "content": "yes do it"}
        # and the answers were spoken back
        assert any("did it: open notepad" in s for s in spoken)
        attach_server(None)


# ---------------------------------------------------------------- silence skip


class TestSilenceSkip:
    def test_pure_silence_never_reaches_whisper(self, monkeypatch):
        from walmai import voice

        def silent_capture(samplerate=16000, **_kw):
            return np.zeros(1600, dtype=np.float32), samplerate

        def boom(*_a, **_k):
            raise AssertionError("transcribe must not run on pure silence")

        monkeypatch.setattr(voice, "record_until_silence", silent_capture)
        monkeypatch.setattr(voice, "transcribe", boom)
        assert voice.listen_once() == ""

    def test_voiced_audio_is_transcribed(self, monkeypatch):
        from walmai import voice

        def voiced_capture(samplerate=16000, **_kw):
            return np.full(1600, 0.2, dtype=np.float32), samplerate

        seen: dict = {}

        def fake_transcribe(audio, sr, language=None):
            seen["len"] = len(audio)
            return "open notepad"

        monkeypatch.setattr(voice, "record_until_silence", voiced_capture)
        monkeypatch.setattr(voice, "transcribe", fake_transcribe)
        assert voice.listen_once() == "open notepad"
        assert seen["len"] == 1600


# ---------------------------------------------------------------- wake word


class TestWakeWordActivation:
    def test_activation_answers_through_the_pipeline(self, monkeypatch):
        """Wake-word mode got the same upgrade: the utterance is answered
        through conversation.ask_engine (agent tools execute), not the raw
        text-only bridge."""
        from walmai import voice, wake_word

        monkeypatch.setattr(voice, "listen_once", lambda language=None: "open notepad")
        spoken: list[str] = []
        # v0.17.0: wake-word activation speaks through the streaming pipeline
        # (speak_fast) — and actually PLAYS it (the old speak(blocking=False)
        # path synthesized without playing).
        monkeypatch.setattr(
            voice, "speak_fast", lambda text, blocking=True: spoken.append(text)
        )

        asked: list[str] = []

        def fake_ask(query):
            asked.append(query)
            return "opened notepad"

        monkeypatch.setattr(conversation, "ask_engine", fake_ask)
        wake_word._default_activate("hey_jarvis")
        assert asked == ["open notepad"]
        assert spoken == ["opened notepad"]
