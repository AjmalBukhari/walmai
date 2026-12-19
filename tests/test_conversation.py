"""Conversation mode tests — the loop logic is exercised with a fake mic and a
fake engine bridge, so no audio hardware is needed."""

from __future__ import annotations

import threading
import time

import pytest

from walmai import conversation


@pytest.fixture(autouse=True)
def _clean_state():
    """Every test starts and ends with the loop stopped."""
    yield
    conversation.stop()


class FakeBridge:
    ready = True

    def __init__(self, replies=None):
        self.replies = replies or {}
        self.asked: list[str] = []

    def ask(self, query: str, **_kw) -> str:
        self.asked.append(query)
        return self.replies.get(query.lower().strip(), f"echo: {query}")


@pytest.fixture
def fake_voice(monkeypatch):
    """Patch walmai.voice with a scripted mic + speaker; returns the state dict.

    The closures read ``state[...]`` at call time, so tests may rebind
    ``fake_voice["script"]`` and the loop picks the new list up.
    """
    from walmai import voice

    state: dict = {"calls": [], "script": [], "spoken": []}

    def listen_once(language=None):
        script = state["script"]
        if script:
            item = script.pop(0)
            if isinstance(item, Exception):
                raise item
            state["calls"].append(item)
            return item
        # default: keep "listening" silently (empty utterances)
        state["calls"].append("")
        return ""

    def listen_stream(
        language=None,
        on_partial=None,
        partial_interval=0.8,
        max_seconds=15.0,
        feedback=None,
    ):
        # v0.17.0: the loop streams; the fake replays the same script and
        # fires one partial so the live-caption path is exercised too.
        text = listen_once(language=language)
        if on_partial and text:
            on_partial(text)
        return text

    def speak(text, blocking=True):
        state["spoken"].append(text)

    monkeypatch.setattr(voice, "listen_once", listen_once)
    monkeypatch.setattr(voice, "listen_stream", listen_stream)
    monkeypatch.setattr(voice, "speak", speak)
    monkeypatch.setattr(voice, "speak_fast", speak)
    return state


@pytest.fixture
def fake_bridge(monkeypatch):
    from walmai import automation

    bridge = FakeBridge()
    monkeypatch.setattr(automation, "bridge", bridge)
    return bridge


def _wait_running(timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        st = conversation.status()
        if not st["running"]:
            pytest.fail(f"conversation not running: {st}")
        return st
    pytest.fail("conversation.status() never reported running")


class TestStopPhrase:
    @pytest.mark.parametrize(
        "text",
        [
            "goodbye",
            "Goodbye!",
            "bye",
            "stop conversation",
            "Stop the conversation",
            "end conversation",
            "exit conversation",
            "quit the chat",
            "ok goodbye",
            "hey WalmAI goodbye",
            "bas karo",
            "bas hai",
            "good night",
        ],
    )
    def test_stop_phrases(self, text):
        assert conversation.is_stop_phrase(text)

    @pytest.mark.parametrize(
        "text",
        [
            "goodbye someone else said that",  # stop word mid-sentence: not an ending
            "",
            "   ",
            "what is the goodbye song",
            "stop",  # bare "stop" is a barge-in word, not a conversation ender
            "hello",
            "conversation mode how does it work",
            "stop the car",  # not a conversation/chat/session
        ],
    )
    def test_not_stop_phrases(self, text):
        assert conversation.is_stop_phrase(text) is False


class TestLoop:
    def test_stop_phrase_ends_loop(self, fake_voice, fake_bridge):
        fake_voice["script"] = ["hello there", "goodbye"]
        st = conversation.start(max_minutes=0)
        assert st["running"]
        deadline = time.time() + 10
        while time.time() < deadline and conversation.status()["running"]:
            time.sleep(0.05)
        st = conversation.status()
        assert not st["running"]
        assert st["stopped_reason"] == "stop phrase heard"
        assert st["turns"] >= 1
        # the greeting was answered through the bridge
        assert "hello there" in fake_bridge.asked

    def test_mic_errors_backoff_then_stop(self, fake_voice, monkeypatch):
        # Every listen raises: after _MAX_CONSECUTIVE_ERRORS the loop stops honestly.
        boom = RuntimeError("PortAudio: no default input device")
        fake_voice["script"] = [boom] * 50
        conversation.start(max_minutes=0)
        deadline = time.time() + 10
        while time.time() < deadline and conversation.status()["running"]:
            time.sleep(0.05)
        st = conversation.status()
        assert not st["running"]
        assert "microphone failed" in st["stopped_reason"]
        assert "PortAudio" in st["error"]

    def test_empty_utterances_keep_listening(self, fake_voice, fake_bridge):
        # Default fake returns "" forever: loop stays running until stopped.
        conversation.start(max_minutes=0)
        time.sleep(0.5)
        st = conversation.status()
        assert st["running"]
        assert st["turns"] == 0
        conversation.stop()
        assert not conversation.status()["running"]

    def test_start_idempotent_and_stop_idempotent(self, fake_voice):
        conversation.start(max_minutes=0)
        first = conversation.status()
        conversation.start(max_minutes=0)
        second = conversation.status()
        assert first["running"] and second["running"]
        conversation.stop()
        conversation.stop()
        assert not conversation.status()["running"]

    def test_stop_by_user_reason(self, fake_voice):
        conversation.start(max_minutes=0)
        time.sleep(0.2)
        conversation.stop()
        st = conversation.status()
        assert not st["running"]
        assert st["stopped_reason"] == "stopped by user"

    def test_turns_recorded_with_replies(self, fake_voice, fake_bridge):
        fake_voice["script"] = ["what is two plus two", "goodbye"]
        conversation.start(max_minutes=0)
        deadline = time.time() + 10
        while time.time() < deadline and conversation.status()["running"]:
            time.sleep(0.05)
        st = conversation.status()
        assert st["turns"] >= 1
        recent = st["recent"]
        assert any(t["user"] == "what is two plus two" and t["reply"] for t in recent)

    def test_engine_failure_is_a_turn_not_a_crash(self, fake_voice, monkeypatch):
        from walmai import automation

        class DeadBridge:
            ready = True

            def ask(self, query, **_kw):
                raise RuntimeError("engine exploded")

        monkeypatch.setattr(automation, "bridge", DeadBridge())
        fake_voice["script"] = ["hello", "goodbye"]
        conversation.start(max_minutes=0)
        deadline = time.time() + 10
        while time.time() < deadline and conversation.status()["running"]:
            time.sleep(0.05)
        st = conversation.status()
        assert not st["running"]  # ended by the stop phrase, loop survived the engine error
        assert st["turns"] >= 1


class TestStatusShape:
    def test_status_keys(self):
        st = conversation.status()
        for key in ("running", "turns", "started_at", "last_turn_at", "max_minutes", "error", "stopped_reason", "recent"):
            assert key in st
        assert isinstance(st["recent"], list)