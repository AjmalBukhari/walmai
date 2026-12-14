"""WalmAI global desktop hotkeys — activate the assistant from anywhere.

``pynput`` installs a system-wide low-level keyboard hook; a background thread
watches for the combo (default ``Ctrl+Alt+W``) and fires the activation
callback even when WalmAI is minimised/hidden.

Key matching is by **canonical identity**, not raw VK codes: Windows reports
left/right modifier variants (VK_LCONTROL vs VK_CONTROL), injected synthetic
keys arrive without scan codes, and pynput renders unmapped keys as ``<87>``.
:func:`_key_id` folds all of those shapes into one token (``ctrl``, ``w``,
``f5``, …) so real presses, synthetic presses and every layout variant all
match the same combo string.

Everything degrades honestly: if the hook cannot be installed (missing
package, no desktop session, permission), :func:`status` reports why and the
rest of the app is unaffected.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Any, Callable

DEFAULT_HOTKEY = "<ctrl>+<alt>+w"

# Windows VK codes for every modifier variant we care about, folded to one id.
_VK_MOD = {
    0x10: "shift", 0xA0: "shift", 0xA1: "shift",  # shift L/R/generic
    0x11: "ctrl", 0xA2: "ctrl", 0xA3: "ctrl",  # control L/R/generic
    0x12: "alt", 0xA4: "alt", 0xA5: "alt",  # menu/alt L/R/generic
    0x5B: "win", 0x5C: "win",  # left/right win key
}

lock = threading.RLock()
_thread: threading.Thread | None = None
_listener: Any = None
_state: dict[str, Any] = {"running": False, "hotkey": "", "error": ""}
_last_fire = 0.0


def available() -> bool:
    try:
        import pynput  # noqa: F401

        return True
    except ImportError:
        return False


def _key_id(key: Any) -> str:
    """Canonical token for a pynput key: 'ctrl', 'w', 'f5', 'vk87', …"""
    # 1. numeric VK attribute (pynput win32 exposes it on many keys)
    vk = getattr(key, "vk", None)
    if isinstance(vk, int) and vk:
        mod = _VK_MOD.get(vk)
        if mod is not None:
            return mod
        if 0x41 <= vk <= 0x5A:  # A-Z
            return chr(vk).lower()
        if 0x30 <= vk <= 0x39:  # 0-9
            return chr(vk)
        if 0x70 <= vk <= 0x87:  # F1-F24
            return f"f{vk - 0x6F}"
        return f"vk{vk}"
    # 2. str() shapes: 'Key.ctrl_l', '<87>', 'w', 'Key.f5'
    s = str(key)
    if s.startswith("Key."):
        inner = s[4:]
        if inner.endswith("_l") or inner.endswith("_r"):
            inner = inner.rsplit("_", 1)[0]
        if inner in ("ctrl", "control"):
            return "ctrl"
        if inner in ("alt", "alt_gr", "altgr", "menu"):
            return "alt"
        if inner == "shift":
            return "shift"
        if inner in ("cmd", "win", "super", "meta"):
            return "win"
        if inner.startswith("f") and inner[1:].isdigit():
            return inner.lower()
        return inner.lower()
    if s.startswith("<") and s.endswith(">"):
        inner = s[1:-1]
        if inner.isdigit():
            n = int(inner)
            mod = _VK_MOD.get(n)
            if mod is not None:
                return mod
            if 0x41 <= n <= 0x5A:
                return chr(n).lower()
            return f"vk{n}"
        return inner.lower()
    if len(s) == 1:
        return s.lower()
    return s.lower()


def parse_combo(combo: str) -> tuple[set[str], str]:
    """'<ctrl>+<alt>+w' -> ({'ctrl', 'alt'}, 'w')."""
    mods: set[str] = set()
    main = ""
    for token in (combo or "").lower().replace("<", "").replace(">", "").split("+"):
        token = token.strip()
        if not token:
            continue
        if token in ("ctrl", "control"):
            mods.add("ctrl")
        elif token in ("alt", "menu", "alt_gr", "altgr"):
            mods.add("alt")
        elif token == "shift":
            mods.add("shift")
        elif token in ("win", "cmd", "super", "meta"):
            mods.add("win")
        else:
            main = token  # letter, digit, f-key, or named key
    return mods, main


# A usable main key: a letter, a digit, or an F-key. Modifier-only combos and
# empty mains are rejected honestly instead of installing a dead hook.
_MAIN_RE = re.compile(r"^(?:[a-z0-9]|f(?:[1-9]|1[0-9]|2[0-4]))$")


def validate_combo(combo: str) -> tuple[bool, str]:
    """(ok, reason) — is *combo* a usable hotkey specification?"""
    combo = (combo or "").strip()
    if not combo:
        return False, "empty hotkey"
    if "+" not in combo and not combo.startswith("<"):
        # bare token: allow single letter/digit/f-key only
        if not _MAIN_RE.match(combo.lower()):
            return False, f"unsupported hotkey '{combo}'"
        return True, ""
    _mods, main = parse_combo(combo)
    if not main or not _MAIN_RE.match(main):
        return False, f"hotkey '{combo}' needs a main key (letter, digit or F-key)"
    return True, ""


def set_combo(combo: str, on_activate: Callable[[], None] | None = None) -> dict[str, Any]:
    """Validate *combo*, persist nothing, and re-install the live hook.

    If the hook is running it restarts with the new combo; if it is stopped
    this only validates (the owner — desktop/CLI — persists + starts it).
    Raises ValueError on an invalid combo.
    """
    ok, reason = validate_combo(combo)
    if not ok:
        raise ValueError(reason)
    global _last_callback
    with lock:
        running = _state["running"]
        cb = on_activate if on_activate is not None else _last_callback
    if running:
        stop()
        start(on_activate=cb, hotkey=combo.strip())
    else:
        with lock:
            _state["hotkey"] = combo.strip()
    if on_activate is not None:
        with lock:
            _last_callback = on_activate
    return status()


_last_callback: Callable[[], None] | None = None


def start(
    on_activate: Callable[[], None] | None = None,
    hotkey: str = DEFAULT_HOTKEY,
) -> dict[str, Any]:
    """Install the global hotkey hook. Returns the status dict."""
    global _thread, _listener, _last_callback
    if on_activate is not None:
        _last_callback = on_activate
    with lock:
        if _state["running"]:
            return dict(_state)
        if not available():
            _state["error"] = "pynput not installed (pip install pynput)"
            return dict(_state)
        try:
            from pynput import keyboard

            want_mods, want_main = parse_combo(hotkey)
            pressed_mods: set[str] = set()

            def _fire() -> None:
                global _last_fire
                now = time.time()
                if now - _last_fire < 0.3:
                    return
                _last_fire = now
                if on_activate is None:
                    return
                t = threading.Thread(target=on_activate, daemon=True)
                t.start()

            def on_press(key) -> None:  # noqa: ANN001
                ident = _key_id(key)
                if ident in want_mods:
                    pressed_mods.add(ident)
                    return
                if want_main and ident == want_main and want_mods <= pressed_mods:
                    _fire()

            def on_release(key) -> None:  # noqa: ANN001
                ident = _key_id(key)
                if ident in want_mods:
                    pressed_mods.discard(ident)

            _listener = keyboard.Listener(on_press=on_press, on_release=on_release)
            _listener.daemon = True
            _listener.start()
            _state.update({"running": True, "hotkey": hotkey, "error": ""})
            _thread = threading.Thread(target=_watchdog, daemon=True, name="hotkeys")
            _thread.start()
        except Exception as exc:  # noqa: BLE001
            _state["error"] = f"{type(exc).__name__}: {exc}"
            _state["running"] = False
        return dict(_state)


def _watchdog() -> None:
    """If the listener thread dies, reflect that honestly in the state."""
    try:
        lst = _listener
        if lst is not None:
            lst.join()
    except Exception:
        pass
    finally:
        with lock:
            if _state.get("running"):
                _state["running"] = False
                _state["error"] = _state.get("error") or "hotkey listener stopped"


def stop() -> dict[str, Any]:
    """Remove the hook (idempotent)."""
    global _thread, _listener
    with lock:
        lst = _listener
        _listener = None
        t = _thread
        _thread = None
        _state["running"] = False
    if lst is not None:
        try:
            lst.stop()
        except Exception:
            pass
    if t is not None:
        t.join(timeout=2.0)
    return dict(_state)


def status() -> dict[str, Any]:
    with lock:
        st = dict(_state)
    st["available"] = available()
    st["default_hotkey"] = DEFAULT_HOTKEY
    return st