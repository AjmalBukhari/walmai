"""WalmAI conversation mode — the server-driven, hands-free voice loop.

Unlike the browser voice page (a client-side loop), this runs on the WalmAI
server: a background thread listens on the default microphone, transcribes
what you say, asks the engine bridge and speaks the reply — turn after turn —
until it is stopped (API / CLI / tray) or you say a stop phrase ("goodbye",
"stop conversation", "bas", …).

Turn-based by design: the mic listens between replies, not during them, so
there is no echo/self-triggering. Every failure is honest — repeated microphone
errors back off exponentially and the loop stops itself with a real error
message instead of spinning forever.
"""

from __future__ import annotations

import re
import threading
import time
from collections import deque
from typing import Any

MAX_TURNS_KEPT = 50
_MAX_CONSECUTIVE_ERRORS = 5

_lock = threading.RLock()
_thread: threading.Thread | None = None
_stop = threading.Event()
_state: dict[str, Any] = {
    "running": False,
    "turns": 0,
    "started_at": 0.0,
    "last_turn_at": 0.0,
    "max_minutes": 0.0,
    "error": "",
    "stopped_reason": "",
}
_turns: deque[dict[str, Any]] = deque(maxlen=MAX_TURNS_KEPT)

# Saying any of these ends the conversation (checked against the whole
# utterance, case-insensitive; an AI-name prefix is optional).
_STOP_RE = re.compile(
    r"^\s*(?:ok(?:ay)?\s+|please\s+|hey\s+|hi\s+)?[a-z0-9]*\s*"
    r"(?:stop|end|exit|close|finish|quit)\s+(?:the\s+)?(?:conversation|talk|chat|session)\b"
    r"|^\s*(?:[a-z0-9]+\s+)*(?:goodbye|good\s+night|bas\s+karo|bas\s+hai|bye)\b[.!?\s]*$",
    re.IGNORECASE,
)


def is_stop_phrase(text: str) -> bool:
    """True when *text* is the user ending the conversation."""
    t = (text or "").strip()
    if not t:
        return False
    return bool(_STOP_RE.match(t) or _STOP_RE.search(t))


def _set(**kw: Any) -> None:
    with _lock:
        _state.update(kw)


def _record(user: str, reply: str) -> None:
    with _lock:
        _turns.append({"ts": time.time(), "user": user, "reply": reply})


def start(max_minutes: float = 10.0) -> dict[str, Any]:
    """Start the conversation loop (idempotent). 0 = no time limit."""
    global _thread
    with _lock:
        if _state["running"]:
            return status()
        _stop.clear()
        _state.update(
            {
                "running": True,
                "turns": 0,
                "started_at": time.time(),
                "last_turn_at": 0.0,
                "max_minutes": float(max_minutes or 0),
                "error": "",
                "stopped_reason": "",
            }
        )
        _turns.clear()
        _thread = threading.Thread(target=_run, args=(float(max_minutes or 0),), daemon=True, name="conversation")
        _thread.start()
        return status()


def stop() -> dict[str, Any]:
    """Stop the loop (idempotent)."""
    global _thread
    _stop.set()
    t = _thread
    _thread = None
    if t is not None:
        t.join(timeout=20.0)
    with _lock:
        _state["running"] = False
        _state["stopped_reason"] = _state.get("stopped_reason") or "stopped by user"
    return status()


def status() -> dict[str, Any]:
    with _lock:
        st = dict(_state)
        recent = list(_turns)[-10:]
    st["recent"] = recent
    return st


# ---------------------------------------------------------------------------
# The loop
# ---------------------------------------------------------------------------


def _run(max_minutes: float) -> None:
    from walmai import orb_state, voice

    errors = 0
    backoff = 0.5
    while not _stop.is_set():
        if max_minutes > 0 and (time.time() - _state["started_at"]) > max_minutes * 60:
            _set(running=False, stopped_reason="time limit reached")
            break
        try:
            orb_state.set_state("hearing")
            text = voice.listen_once()
        except Exception as exc:  # noqa: BLE001 — mic failure must be honest, not fatal
            errors += 1
            _set(error=f"{type(exc).__name__}: {exc}")
            orb_state.set_state("idle")
            if errors >= _MAX_CONSECUTIVE_ERRORS:
                _set(running=False, stopped_reason=f"microphone failed {errors}x: {exc}")
                break
            time.sleep(backoff)
            backoff = min(backoff * 2, 15.0)
            continue
        errors = 0
        backoff = 0.5
        if _stop.is_set():
            break
        text = (text or "").strip()
        if not text:
            continue  # silence — keep listening

        with _lock:
            _state["turns"] = int(_state["turns"]) + 1
            _state["last_turn_at"] = time.time()
            _state["error"] = ""
        _record(text, "")

        if is_stop_phrase(text):
            _record(text, "(conversation ended)")
            _set(running=False, stopped_reason="stop phrase heard")
            break

        orb_state.set_state("thinking")
        reply = ""
        try:
            from walmai import automation

            if automation.bridge.ready:
                reply = automation.bridge.ask(text) or ""
        except Exception as exc:  # noqa: BLE001 — engine failure is a turn, not a crash
            reply = ""
            _set(error=f"engine: {type(exc).__name__}: {exc}")
        if reply:
            with _lock:
                # fill the reply into the turn we just recorded
                if _turns:
                    _turns[-1]["reply"] = reply
            orb_state.set_state("speaking")
            try:
                voice.speak(reply, blocking=True)
            except Exception as exc:  # noqa: BLE001 — playback failure: turn still counts
                _set(error=f"playback: {type(exc).__name__}: {exc}")
        orb_state.set_state("idle")

    with _lock:
        if _state["running"]:
            _state["running"] = False
            _state.setdefault("stopped_reason", "stopped")