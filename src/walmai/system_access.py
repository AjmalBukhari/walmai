"""WalmAI system access — real OS control, opt-in and audited.

Master switch: ``[system] access_enabled`` in ``~/.walmai/config.toml``
(Settings → System Access). While disabled, every control call raises
:class:`SystemAccessDenied` and the API answers 403 — nothing happens
silently, nothing is faked. Every action that *does* run is appended to
``~/.walmai/system-audit.jsonl``.

Windows implementation (the desktop edition's platform):

* screenshot — PowerShell ``System.Drawing`` CopyFromScreen of the primary
  monitor (zero third-party dependencies; same approach OpenJarvis uses)
* mouse — ``SetCursorPos`` + ``mouse_event`` (move / click / double / scroll)
* keyboard — ``SendInput`` ``KEYEVENTF_UNICODE`` for text, VK codes for keys
* launch — ``os.startfile`` with the OS default handler

Non-Windows platforms raise :class:`SystemAccessUnsupported` — honest error,
never a fake success.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from walmai.config import load_config

_LOCK = threading.Lock()
_AUDIT_MAX_BYTES = 10 * 1024 * 1024  # rotate past ~10 MB


class SystemAccessDenied(RuntimeError):
    """The system-access master switch is off."""


class SystemAccessUnsupported(RuntimeError):
    """The requested control is not available on this platform."""


def _is_windows() -> bool:
    return sys.platform == "win32"


def _require_enabled() -> None:
    if not load_config().system.access_enabled:
        raise SystemAccessDenied(
            "System access is disabled. Enable it in Settings → System Access first."
        )
    if not _is_windows():
        raise SystemAccessUnsupported(
            "System control (mouse/keyboard/screen) is Windows-only in this edition."
        )


def _require_access() -> None:
    """Enabled-check only (cross-platform actions like shell commands)."""
    if not load_config().system.access_enabled:
        raise SystemAccessDenied(
            "System access is disabled. Enable it in Settings → System Access first."
        )


def run_command(command: str, timeout: float = 60.0) -> tuple[str, int]:
    """Run a shell command (gated + audited). Returns (output, exit_code)."""
    _require_access()
    command = (command or "").strip()
    if not command:
        raise ValueError("empty command")
    audit("system_command", command)
    try:
        proc = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=max(1.0, timeout),
            encoding="utf-8",
            errors="replace",
        )
        out = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
        return out.strip(), int(proc.returncode)
    except subprocess.TimeoutExpired:
        return f"[command timed out after {timeout}s]", 124


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------


def _audit_path() -> Path:
    from walmai.config import walmai_home

    p = walmai_home() / "system-audit.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def audit(action: str, detail: str = "") -> None:
    """Append one entry to the audit log (rotates when it grows huge)."""
    entry = {"ts": time.time(), "action": action, "detail": detail[:500]}
    try:
        with _LOCK:
            p = _audit_path()
            if p.exists() and p.stat().st_size > _AUDIT_MAX_BYTES:
                lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
                p.write_text("\n".join(lines[-2000:]) + "\n", encoding="utf-8")
            with open(p, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass  # audit is best-effort; never break the action itself


def audit_tail(limit: int = 100) -> list[dict[str, Any]]:
    try:
        p = _audit_path()
        if not p.exists():
            return []
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        out: list[dict[str, Any]] = []
        for line in lines[-max(1, limit) :]:
            try:
                out.append(json.loads(line))
            except Exception:
                continue
        return out
    except OSError:
        return []


# ---------------------------------------------------------------------------
# Screen
# ---------------------------------------------------------------------------

_PS_CAPTURE = r"""
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap($b.Width, $b.Height)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($b.X, $b.Y, 0, 0, $bmp.Size)
$bmp.Save("{path}", [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose()
"""


def screenshot() -> Path:
    """Capture the primary monitor to a PNG; returns the file path."""
    _require_enabled()
    import tempfile

    fd, tmp = tempfile.mkstemp(prefix="walmai-shot-", suffix=".png")
    os.close(fd)
    script = _PS_CAPTURE.replace("{path}", Path(tmp).as_posix())
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            check=True,
            capture_output=True,
            timeout=20,
        )
        if not Path(tmp).exists() or Path(tmp).stat().st_size == 0:
            raise RuntimeError("screen capture produced no image")
    except Exception as exc:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        audit("screenshot", f"failed: {exc}")
        raise SystemAccessUnsupported(f"Screen capture failed: {exc}") from exc
    audit("screenshot", str(tmp))
    return Path(tmp)


def _metrics() -> dict[str, int]:
    """Virtual/primary screen metrics via user32 (0 on other platforms)."""
    if not _is_windows():
        return {}
    user32 = ctypes.windll.user32
    names = {
        "primary_w": 0,  # SM_CXSCREEN
        "primary_h": 1,  # SM_CYSCREEN
        "vx": 76,  # SM_XVIRTUALSCREEN
        "vy": 77,  # SM_YVIRTUALSCREEN
        "vw": 78,  # SM_CXVIRTUALSCREEN
        "vh": 79,  # SM_CYVIRTUALSCREEN
    }
    return {k: int(user32.GetSystemMetrics(v)) for k, v in names.items()}


def cursor_pos() -> tuple[int, int]:
    """Current cursor position in virtual-desktop coordinates."""
    if not _is_windows():
        return (0, 0)

    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    p = POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
    return (p.x, p.y)


# ---------------------------------------------------------------------------
# Mouse
# ---------------------------------------------------------------------------

_MOUSE_LEFTDOWN = 0x0002
_MOUSE_LEFTUP = 0x0004
_MOUSE_RIGHTDOWN = 0x0008
_MOUSE_RIGHTUP = 0x0010
_MOUSE_WHEEL = 0x0800


def mouse_move(x: int, y: int) -> None:
    """Move the cursor to virtual-desktop coordinates."""
    _require_enabled()
    ctypes.windll.user32.SetCursorPos(int(x), int(y))
    audit("mouse_move", f"{x},{y}")


def mouse_click(button: str = "left", clicks: int = 1) -> None:
    """Click at the current cursor position."""
    _require_enabled()
    button = (button or "left").lower()
    if button not in ("left", "right", "double"):
        raise ValueError(f"unknown button: {button!r} (left|right|double)")
    me = ctypes.windll.user32.mouse_event
    n = 2 if button == "double" else max(1, int(clicks))
    if button == "right":
        down, up = _MOUSE_RIGHTDOWN, _MOUSE_RIGHTUP
    else:
        down, up = _MOUSE_LEFTDOWN, _MOUSE_LEFTUP
    for _ in range(n):
        me(down, 0, 0, 0, 0)
        me(up, 0, 0, 0, 0)
        if button == "double":
            break
    audit("mouse_click", f"{button} x{n}")


def mouse_scroll(amount: int) -> None:
    """Scroll the wheel; positive = up, negative = down (notch units)."""
    _require_enabled()
    ctypes.windll.user32.mouse_event(_MOUSE_WHEEL, 0, 0, int(amount) * 120, 0)
    audit("mouse_scroll", str(amount))


# ---------------------------------------------------------------------------
# Keyboard
# ---------------------------------------------------------------------------


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_ushort),
        ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_ulong),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _INPUT(ctypes.Structure):
    """Exact Win64 INPUT layout: ULONG type + 32-byte union (cbSize=40)."""

    class _U(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]

    _fields_ = [("type", ctypes.c_ulong), ("U", _U)]


_KEYEVENTF_UNICODE = 0x0004
_KEYEVENTF_KEYUP = 0x0002

_NAMED_KEYS = {
    "enter": 0x0D,
    "return": 0x0D,
    "tab": 0x09,
    "escape": 0x1B,
    "esc": 0x1B,
    "backspace": 0x08,
    "delete": 0x2E,
    "space": 0x20,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73,
    "f5": 0x74, "f6": 0x75, "f7": 0x76, "f8": 0x77,
    "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
}


def _send_input(inputs: list[_INPUT]) -> None:
    """Deliver keyboard events via SendInput; raise if any event is dropped."""
    arr = (_INPUT * len(inputs))(*inputs)
    sent = ctypes.windll.user32.SendInput(len(inputs), arr, ctypes.sizeof(_INPUT))
    if sent != len(inputs):
        raise OSError(f"SendInput delivered {sent}/{len(inputs)} events")


def keyboard_text(text: str, chunk: int = 96) -> None:
    """Type *text* with SendInput KEYEVENTF_UNICODE (any script)."""
    _require_enabled()
    if not text:
        return
    events: list[_INPUT] = []
    for ch in text:
        for flags in (_KEYEVENTF_UNICODE, _KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP):
            inp = _INPUT()
            inp.type = 1  # INPUT_KEYBOARD
            inp.U.ki = _KEYBDINPUT(0, ord(ch) if ord(ch) <= 0xFFFF else 0, flags, 0, None)
            events.append(inp)
    # Send in chunks (SendInput buffers a bounded number of events per call).
    for i in range(0, len(events), chunk * 2):
        _send_input(events[i : i + chunk * 2])
        time.sleep(0.005)
    audit("keyboard_text", f"{len(text)} chars")


def keyboard_key(name: str) -> None:
    """Press a named key (enter/tab/escape/backspace/f1-f12/arrows/...)."""
    _require_enabled()
    key = (name or "").lower().strip()
    vk = _NAMED_KEYS.get(key)
    if vk is None:
        raise ValueError(
            f"unknown key: {name!r} (known: {', '.join(sorted(set(_NAMED_KEYS)))})"
        )
    events: list[_INPUT] = []
    for flags in (0, _KEYEVENTF_KEYUP):
        inp = _INPUT()
        inp.type = 1
        inp.U.ki = _KEYBDINPUT(vk, 0, flags, 0, None)
        events.append(inp)
    _send_input(events)
    audit("keyboard_key", key)


# ---------------------------------------------------------------------------
# Launch
# ---------------------------------------------------------------------------


def launch(target: str) -> None:
    """Open a file/URL/app with the OS default handler."""
    _require_enabled()
    target = (target or "").strip()
    if not target:
        raise ValueError("empty launch target")
    if _is_windows():
        os.startfile(target)  # type: ignore[attr-defined]  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", target])
    else:
        subprocess.Popen(["xdg-open", target])
    audit("launch", target)


# ---------------------------------------------------------------------------
# Info
# ---------------------------------------------------------------------------


def info() -> dict[str, Any]:
    cfg = load_config()
    m = _metrics()
    try:
        cx, cy = cursor_pos()
    except Exception:
        cx = cy = 0
    return {
        "platform": sys.platform,
        "supported": _is_windows(),
        "access_enabled": bool(cfg.system.access_enabled),
        "screen": m,
        "cursor": {"x": cx, "y": cy},
        "audit_entries": len(audit_tail(5000)),
    }
