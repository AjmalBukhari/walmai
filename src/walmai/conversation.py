"""WalmAI conversation mode — the server-driven, hands-free voice loop.

Unlike the browser voice page (a client-side loop), this runs on the WalmAI
server: a background thread listens on the default microphone, transcribes
what you say, asks the engine and speaks the reply — turn after turn —
until it is stopped (API / CLI / tray) or you say a stop phrase ("goodbye",
"stop conversation", "bas", …).

Voice turns go through the server's OWN chat pipeline (``/v1/chat/completions``
over loopback — the exact route the UI uses): the agent's tools execute, so
spoken commands actually *perform* (open apps, control the system, search…),
not just describe. A rolling turn history gives follow-ups and spoken
confirmations ("yes") their context. Without an attached server port the loop
falls back to the legacy engine bridge (text-only).

Turn-based by design: the mic listens between replies, not during them, so
there is no echo/self-triggering. Every failure is honest — repeated microphone
errors back off exponentially, the orb shows the *error* state and the loop
stops itself with a real error message instead of spinning forever. With
``desktop.always_listening`` on, the desktop shell's watchdog restarts it
after failures (a re-plugged mic recovers on its own) but never resurrects a
deliberate stop.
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
    "screen": False,
}
_turns: deque[dict[str, Any]] = deque(maxlen=MAX_TURNS_KEPT)

# The server's own loopback port (set by serve_cmd via attach_server). Voice
# turns ride the real chat pipeline through it — agent tools, memory, persona.
_server_port: int | None = None
# Rolling voice-session context (user/assistant pairs) so follow-ups and
# spoken confirmations have memory even though each HTTP turn is one-shot.
_history: deque[dict[str, str]] = deque(maxlen=16)

_EXPLICIT_STOP_REASONS = {"stopped by user", "stop phrase heard", "time limit reached"}


def attach_server(port: int | None) -> None:
    """Point the loop at the WalmAI server's loopback port (``None`` = detach).

    With a port attached, every voice turn is posted to this server's
    ``/v1/chat/completions`` — the same endpoint the UI chat uses — so the
    agent's tools execute and the reply can speak the real result. Without
    one, turns fall back to the legacy engine bridge (text only).
    """
    global _server_port
    _server_port = int(port) if port else None


def is_explicit_stop(stopped_reason: str) -> bool:
    """True when the loop ended because the USER ended it (tray / API / stop
    phrase / time limit). The always-listening watchdog must not resurrect
    those. Failure stops (e.g. ``microphone failed 5x: …``) are NOT explicit —
    the watchdog retries, so a re-plugged mic or a returned provider recovers
    on its own."""
    return (stopped_reason or "").strip() in _EXPLICIT_STOP_REASONS


def _chat_headers() -> dict[str, str]:
    """Bearer header when a local OpenJarvis API key is configured (the UI
    sends the same one); keyless local installs stay header-free."""
    import os

    key = os.environ.get("OPENJARVIS_API_KEY", "").strip()
    return {"Authorization": f"Bearer {key}"} if key else {}


def ask_engine(query: str) -> str:
    """One voice turn through the full agent chat pipeline.

    Preferred: the attached server's ``/v1/chat/completions`` over loopback
    (agent tools execute, persona + memory apply, rolling history provides
    context). Fallback: the legacy engine bridge when no server is attached.
    Raises ``RuntimeError`` with an honest message on engine/HTTP failure.
    """
    messages = [*_history, {"role": "user", "content": query}]
    port = _server_port
    if port:
        import httpx

        try:
            r = httpx.post(
                f"http://127.0.0.1:{port}/v1/chat/completions",
                json={"messages": messages, "stream": False},
                headers=_chat_headers(),
                timeout=300.0,
            )
        except Exception as exc:  # noqa: BLE001 — honest transport failure
            raise RuntimeError(f"server chat unreachable on port {port}: {exc}") from exc
        if r.status_code != 200:
            detail = ""
            try:
                detail = str(r.json().get("detail", ""))[:200]
            except Exception:
                detail = (r.text or "")[:200]
            raise RuntimeError(f"chat HTTP {r.status_code}: {detail}")
        data = r.json()
        content = ""
        try:
            content = str(data["choices"][0]["message"]["content"] or "")
        except Exception:
            content = str(data.get("content") or data.get("text") or "")
        return content.strip()
    # Legacy fallback: the in-process engine bridge (no tools, no history).
    from walmai import automation

    if not automation.bridge.ready:
        raise RuntimeError("engine bridge not initialised")
    return automation.bridge.ask(query) or ""

# DeskDive ports -----------------------------------------------------------
# Physical takeover: a real mouse click or keypress while the AI is thinking
# or speaking pauses it (the answer stays unsaid; the loop returns to
# listening). Voice barge-in: the user's voice during playback interrupts TTS.
_takeover = threading.Event()
_phase = "listening"  # listening | thinking | speaking


def _set_phase(phase: str) -> None:
    global _phase
    _phase = phase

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


def start(max_minutes: float = 10.0, screen: bool | None = None) -> dict[str, Any]:
    """Start the conversation loop (idempotent). 0 = no time limit.

    ``screen`` (default: the ``desktop.conversation_screen`` config) makes
    every turn screen-aware: the foreground window, cursor position and a
    fresh screenshot path are appended to the query — DeskDive's voice+screen
    live session in text form, no vision model required.
    """
    if screen is None:
        try:
            from walmai import config as wconfig

            screen = bool(wconfig.load_config().desktop.conversation_screen)
        except Exception:
            screen = False
    global _thread
    with _lock:
        if _state["running"]:
            return status()
        _stop.clear()
        _takeover.clear()
        _state.update(
            {
                "running": True,
                "turns": 0,
                "started_at": time.time(),
                "last_turn_at": 0.0,
                "max_minutes": float(max_minutes or 0),
                "error": "",
                "stopped_reason": "",
                "screen": bool(screen),
            }
        )
        _turns.clear()
        _history.clear()  # a new session starts with clean context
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
    st["phase"] = _phase
    return st


# ---------------------------------------------------------------------------
# DeskDive ports: physical takeover listener + voice barge-in + screen context
# ---------------------------------------------------------------------------


def _start_takeover_listener() -> list[Any] | None:
    """pynput listeners: a physical click/key during a reply pauses the AI."""
    try:
        from pynput import keyboard, mouse

        def _take(_what: Any) -> None:
            if _phase in ("thinking", "speaking"):
                _takeover.set()
                if _phase == "speaking":
                    from walmai import voice

                    try:
                        voice.interrupt()
                    except Exception:
                        pass

        m = mouse.Listener(on_click=lambda x, y, b, p: _take("click"))
        k = keyboard.Listener(on_press=lambda key: _take("key"))
        m.daemon = True
        k.daemon = True
        m.start()
        k.start()
        return [m, k]
    except Exception:
        return None  # no pynput (headless): takeover silently degrades


def _stop_takeover_listener(listeners: list[Any] | None) -> None:
    for lst in listeners or []:
        try:
            lst.stop()
        except Exception:
            pass


def _barge_listener(speak_done: threading.Event) -> None:
    """Interrupt TTS the moment the user's voice is heard during playback."""
    from walmai import voice

    try:
        voice.record_until_silence(
            max_seconds=300.0, on_speech=voice.interrupt, stop_event=speak_done
        )
    except Exception:
        pass  # no mic / stream conflict: barge-in silently degrades


def _screen_context() -> str:
    """Live screen context for this turn: foreground window, cursor, screenshot."""
    from walmai import system_access

    parts: list[str] = []
    try:
        fw = system_access.foreground_window() or {}
        title = (fw.get("title") or "").strip()
        parts.append(f"foreground window: {title}" if title else "foreground window: (none focused)")
    except Exception:
        pass
    try:
        cx, cy = system_access.cursor_pos()
        parts.append(f"cursor at ({cx}, {cy})")
    except Exception:
        pass
    try:
        parts.append(f"screenshot saved to {system_access.screenshot()}")
    except Exception:
        pass
    return " | ".join(parts)


# ---------------------------------------------------------------------------
# The loop
# ---------------------------------------------------------------------------


def _run(max_minutes: float) -> None:
    from walmai import orb_state, voice

    errors = 0
    backoff = 0.5
    listeners = _start_takeover_listener()
    try:
        while not _stop.is_set():
            if max_minutes > 0 and (time.time() - _state["started_at"]) > max_minutes * 60:
                _set(running=False, stopped_reason="time limit reached")
                break
            _set_phase("listening")
            _takeover.clear()
            try:
                orb_state.set_state("hearing")
                text = voice.listen_once()
            except Exception as exc:  # noqa: BLE001 — mic failure must be honest, not fatal
                errors += 1
                _set(error=f"{type(exc).__name__}: {exc}")
                orb_state.set_state("idle")
                if errors >= _MAX_CONSECUTIVE_ERRORS:
                    _set(running=False, stopped_reason=f"microphone failed {errors}x: {exc}")
                    try:
                        # Honest overlay: the mic is dead — show the error state
                        # (it clears by itself when the always-listening watchdog
                        # gets the loop running again).
                        orb_state.set_state("error")
                    except Exception:
                        pass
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

            # Screen-aware turn (DeskDive voice+screen live session, text form).
            query = text
            if _state.get("screen"):
                ctx = _screen_context()
                if ctx:
                    query = f"{text}\n\n[screen context] {ctx}"

            _set_phase("thinking")
            orb_state.set_state("thinking")
            reply = ""
            try:
                # Full agent pipeline (server chat route): the tools in the
                # answer EXECUTE — spoken commands perform, not just describe.
                reply = ask_engine(query)
            except Exception as exc:  # noqa: BLE001 — engine failure is a turn, not a crash
                reply = ""
                _set(error=f"engine: {type(exc).__name__}: {exc}")
            if reply:
                # Rolling session context for follow-ups / spoken confirmations
                # (the raw utterance, never the screen-context appendix).
                _history.append({"role": "user", "content": text})
                _history.append({"role": "assistant", "content": reply})
                with _lock:
                    # fill the reply into the turn we just recorded
                    if _turns:
                        _turns[-1]["reply"] = reply
                if _takeover.is_set():
                    # DeskDive physical takeover: the user grabbed mouse/keyboard
                    # while the AI was thinking — the answer is ready but stays
                    # unsaid; the loop goes back to listening.
                    _takeover.clear()
                    orb_state.set_state("idle")
                    continue
                _set_phase("speaking")
                orb_state.set_state("speaking")
                speak_done = threading.Event()
                threading.Thread(
                    target=_barge_listener, args=(speak_done,), daemon=True, name="barge-in"
                ).start()
                try:
                    voice.speak(reply, blocking=True)
                except Exception as exc:  # noqa: BLE001 — playback failure: turn still counts
                    _set(error=f"playback: {type(exc).__name__}: {exc}")
                finally:
                    speak_done.set()
            _set_phase("listening")
            orb_state.set_state("idle")
    finally:
        _stop_takeover_listener(listeners)

    with _lock:
        if _state["running"]:
            _state["running"] = False
            _state.setdefault("stopped_reason", "stopped")
