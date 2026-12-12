"""Orb state bridge — server voice-loop states → desktop orb (spec 004).

File-based, same-machine: the WalmAI server (and CLI voice loop) write the
current state to ``~/.walmai/orb-state.json``; the desktop orb widget polls
it and reacts (Ultron's exact colours: idle/hearing/thinking/speaking).

Atomic writes + timestamps; ``get_state`` auto-idles stale *active* states so
the orb can never freeze after a crash. Clients that know more than the
server (e.g. the UI while the mic is open) announce states through
``POST /v1/walmai/state``.
"""

from __future__ import annotations

import json
import os
import time

VALID = {"idle", "hearing", "thinking", "speaking", "paused", "error", "starting"}
ACTIVE = {"hearing", "thinking", "speaking"}
STALE_SECONDS = 45.0


def _path():
    from walmai.config import state_dir

    return state_dir() / "orb-state.json"


def set_state(state: str) -> None:
    """Record the current voice-loop state (atomic; never raises)."""
    if state not in VALID:
        return
    try:
        p = _path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps({"state": state, "ts": time.time()}), encoding="utf-8"
        )
        os.replace(tmp, p)
    except Exception:
        pass  # voice state is best-effort; never break the request path


def get_state(max_age: float | None = STALE_SECONDS) -> str:
    """Current state; stale *active* states degrade to idle."""
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
        st = str(d.get("state", "idle"))
        ts = float(d.get("ts", 0))
        if st in ACTIVE and max_age and time.time() - ts > max_age:
            return "idle"
        return st if st in VALID else "idle"
    except Exception:
        return "idle"


def watch(widget, poll: float = 0.35, stop=None):
    """Poll the bridge and drive ``widget.set_state`` on a daemon thread."""
    import threading

    last: list[str] = [""]

    def loop() -> None:
        while not (stop and stop.is_set()):
            st = get_state()
            if st != last[0]:
                last[0] = st
                try:
                    widget.set_state(st)
                except Exception:
                    pass
            time.sleep(poll)

    t = threading.Thread(target=loop, daemon=True, name="orb-state-watch")
    t.start()
    return t