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

from walmai.config import load_config, state_dir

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
# Window control (foreground window — real Win32)
# ---------------------------------------------------------------------------

_SHOW_MINIMIZE = 6
_SHOW_MAXIMIZE = 3
_SHOW_RESTORE = 9


def _foreground_hwnd() -> int:
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        raise RuntimeError("no foreground window")
    return int(hwnd)


def foreground_window() -> dict[str, Any]:
    """Title + geometry of the current foreground window (real)."""
    _require_enabled()
    if not _is_windows():
        raise SystemAccessUnsupported("window control is Windows-only")
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        # No foreground window right now (different desktop session, or a
        # transient state) — honest empty result, not an error.
        return {"title": "", "hwnd": 0, "x": None, "y": None, "width": None, "height": None}
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    rect = _RECT()
    ok = user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return {
        "title": buf.value,
        "hwnd": hwnd,
        "x": rect.left if ok else None,
        "y": rect.top if ok else None,
        "width": (rect.right - rect.left) if ok else None,
        "height": (rect.bottom - rect.top) if ok else None,
    }


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


def window_action(action: str, x: int | None = None, y: int | None = None,
                  width: int | None = None, height: int | None = None) -> dict[str, Any]:
    """Minimise/maximise/restore/move/resize the foreground window (real)."""
    _require_enabled()
    if not _is_windows():
        raise SystemAccessUnsupported("window control is Windows-only")
    action = (action or "").strip().lower()
    if action in ("minimize", "maximize", "restore"):
        user32 = ctypes.windll.user32
        hwnd = _foreground_hwnd()
        cmd = {"minimize": _SHOW_MINIMIZE, "maximize": _SHOW_MAXIMIZE, "restore": _SHOW_RESTORE}[action]
        user32.ShowWindow(hwnd, cmd)
        audit("window_action", action)
    elif action in ("move", "resize"):
        # Validate geometry BEFORE touching the foreground window: a missing
        # window must not mask a bad request (and vice versa).
        if x is None or y is None or width is None or height is None:
            raise ValueError("move/resize require x, y, width and height")
        user32 = ctypes.windll.user32
        hwnd = _foreground_hwnd()
        ok = user32.MoveWindow(hwnd, int(x), int(y), int(width), int(height), True)
        if not ok:
            raise OSError("MoveWindow failed")
        audit("window_action", f"{action} {x},{y} {width}x{height}")
    else:
        raise ValueError(f"unknown window action: {action!r} (minimize|maximize|restore|move|resize)")
    time.sleep(0.05)
    return foreground_window()


# ---------------------------------------------------------------------------
# Power (lock / sleep / shutdown — real, gated, audited)
# ---------------------------------------------------------------------------


def power_action(action: str) -> str:
    """lock | sleep | shutdown | cancel_shutdown — real OS power actions."""
    _require_access()  # cross-platform gate; the actions themselves are Windows-first
    action = (action or "").strip().lower()
    if action == "lock":
        if _is_windows():
            subprocess.Popen(
                ["rundll32.exe", "user32.dll,LockWorkStation"],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            )
        elif sys.platform == "darwin":
            subprocess.Popen(["pmset", "displaysleepnow"])
        else:
            subprocess.Popen(["loginctl", "lock-session"])
        audit("power_lock", "")
        return "locked"
    if action == "sleep":
        if _is_windows():
            # powrprof SetSuspendState(hibernate=0, forceCritical=1, disableWake=0)
            res = ctypes.windll.powrprof.SetSuspendState(0, 1, 0)
            if not res:
                raise OSError("SetSuspendState returned 0 (sleep refused)")
        elif sys.platform == "darwin":
            subprocess.Popen(["pmset", "sleepnow"])
        else:
            subprocess.Popen(["systemctl", "suspend"])
        audit("power_sleep", "")
        return "sleeping"
    if action == "shutdown":
        if _is_windows():
            # 10s grace so the user can abort with `shutdown /a` from the UI.
            subprocess.Popen(["shutdown", "/s", "/t", "10"])
        else:
            subprocess.Popen(["shutdown", "-h", "now"])
        audit("power_shutdown", "scheduled")
        return "shutdown scheduled"
    if action == "cancel_shutdown":
        if _is_windows():
            subprocess.run(["shutdown", "/a"], capture_output=True, timeout=10)
        audit("power_cancel_shutdown", "")
        return "cancelled"
    raise ValueError(f"unknown power action: {action!r} (lock|sleep|shutdown|cancel_shutdown)")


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


def audit_clear() -> int:
    """Delete all audit history (the clear itself is audited). Returns entries removed."""
    removed = len(audit_tail(10_000_000))
    try:
        p = _audit_path()
        if p.exists():
            p.unlink()
    except OSError:
        pass
    audit("audit_cleared", f"removed {removed} entries")
    return removed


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
# Volume / media keys (real hardware key events — VK_VOLUME_*, VK_MEDIA_*)
# ---------------------------------------------------------------------------

_VK_VOLUME_MUTE = 0xAD
_VK_VOLUME_DOWN = 0xAE
_VK_VOLUME_UP = 0xAF
_VK_MEDIA_NEXT_TRACK = 0xB0
_VK_MEDIA_PREV_TRACK = 0xB1
_VK_MEDIA_STOP = 0xB2
_VK_MEDIA_PLAY_PAUSE = 0xB3

_MEDIA_ACTIONS = {
    "play_pause": _VK_MEDIA_PLAY_PAUSE,
    "next": _VK_MEDIA_NEXT_TRACK,
    "prev": _VK_MEDIA_PREV_TRACK,
    "stop": _VK_MEDIA_STOP,
    "volume_up": _VK_VOLUME_UP,
    "volume_down": _VK_VOLUME_DOWN,
    "mute": _VK_VOLUME_MUTE,
}


def _press_vk(vk: int, times: int = 1) -> None:
    """Press a virtual key *times* times via keybd_event (real key events)."""
    _require_enabled()
    user32 = ctypes.windll.user32
    for _ in range(max(1, int(times))):
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, 1, 0)  # KEYEVENTF_KEYUP
        time.sleep(0.02)


def media_action(action: str) -> None:
    """Send a real media/volume key event (play_pause, next, prev, stop, volume_*)."""
    key = (action or "").strip().lower()
    vk = _MEDIA_ACTIONS.get(key)
    if vk is None:
        raise ValueError(
            f"unknown media action: {action!r} (known: {', '.join(sorted(_MEDIA_ACTIONS))})"
        )
    _press_vk(vk)
    audit("media_action", key)


def volume_steps(action: str, steps: int = 1) -> None:
    """Volume up/down/mute via the real hardware volume key events."""
    key = (action or "").strip().lower()
    if key == "up":
        _press_vk(_VK_VOLUME_UP, steps)
        audit("volume_up", f"x{steps}")
    elif key == "down":
        _press_vk(_VK_VOLUME_DOWN, steps)
        audit("volume_down", f"x{steps}")
    elif key == "mute":
        _press_vk(_VK_VOLUME_MUTE)
        audit("volume_mute", "")
    else:
        raise ValueError(f"unknown volume action: {action!r} (up|down|mute)")


# Absolute volume via the classic WinMM API (waveOutGet/SetVolume) — pure
# ctypes, no COM and no subprocess. On Windows 10 waveOut proxies to the
# master audio endpoint, so this IS the real system volume. (The Core Audio
# COM route needs the MMDeviceEnumerator CLSID registered; some stripped
# installations lack it — waveOut always works.)
_winmm = ctypes.windll.winmm if _is_windows() else None


def _wave_out_packed(level: float) -> int:
    """0.0-1.0 -> the DWORD waveOutSetVolume wants (left|right, 0-65535)."""
    v = max(0, min(65535, int(round(level * 65535))))
    return (v << 16) | v


def volume_get() -> float | None:
    """Current master volume 0.0-1.0 (real waveOut reading), or None."""
    _require_enabled()
    if not _is_windows():
        return None
    try:
        out = ctypes.c_uint(0)
        rc = _winmm.waveOutGetVolume(None, ctypes.byref(out))
        if rc != 0:
            return None
        left = out.value & 0xFFFF
        right = (out.value >> 16) & 0xFFFF
        return round(max(left, right) / 65535.0, 4)
    except Exception:
        return None


def volume_set(level: float) -> float:
    """Set the master volume 0.0-1.0 (real waveOut call). Returns it."""
    _require_enabled()
    if not _is_windows():
        return max(0.0, min(1.0, float(level)))
    level = max(0.0, min(1.0, float(level)))
    _winmm.waveOutSetVolume(None, _wave_out_packed(level))
    audit("volume_set", f"{level:.2f}")
    return level


# ---------------------------------------------------------------------------
# Info
# ---------------------------------------------------------------------------


def _vitals() -> dict[str, Any]:
    """Real device vitals via psutil — CPU/RAM/disk/uptime/battery/OS."""
    out: dict[str, Any] = {}
    try:
        import platform

        import psutil

        out["cpu_percent"] = psutil.cpu_percent(interval=0.15)
        vm = psutil.virtual_memory()
        out["ram"] = {"used": vm.used, "total": vm.total, "percent": vm.percent}
        if _is_windows():
            drive = (os.environ.get("SystemDrive") or "C:") + "\\"
        else:
            drive = "/"
        try:
            du = psutil.disk_usage(drive)
            out["disk"] = {"used": du.used, "total": du.total, "percent": du.percent, "drive": drive}
        except OSError:
            pass
        out["uptime_s"] = max(0.0, time.time() - psutil.boot_time())
        try:
            b = psutil.sensors_battery()
            out["battery"] = {"percent": b.percent, "plugged_in": b.power_plugged} if b else None
        except Exception:
            out["battery"] = None
        out["os"] = platform.platform()
        out["hostname"] = platform.node()
        try:
            cpu = platform.processor()
            out["cpu_name"] = cpu if cpu else "unknown"
        except Exception:
            pass
    except Exception:
        pass  # vitals are best-effort; the page still works without them
    return out


def info() -> dict[str, Any]:
    cfg = load_config()
    m = _metrics()
    try:
        cx, cy = cursor_pos()
    except Exception:
        cx = cy = 0
    out: dict[str, Any] = {
        "platform": sys.platform,
        "supported": _is_windows(),
        "access_enabled": bool(cfg.system.access_enabled),
        "screen": m,
        "cursor": {"x": cx, "y": cy},
        "audit_entries": len(audit_tail(5000)),
        "vitals": _vitals(),
    }
    # Foreground window title + master volume are privacy-sensitive: only
    # exposed while system access is enabled (the user's explicit opt-in).
    if cfg.system.access_enabled and _is_windows():
        try:
            out["foreground_window"] = foreground_window()
        except Exception:
            out["foreground_window"] = None
        try:
            out["volume"] = volume_get()
        except Exception:
            out["volume"] = None
    return out


def context_prompt() -> str:
    """Live system-awareness block for the chat system prompt.

    The model only answers "can you access my system?" truthfully if it KNOWS
    what it can really do right now. This block is regenerated on every chat
    request, so it always reflects the live master switch, the live master
    volume, the live foreground window and the real machine specs — never a
    stale guess.
    """
    try:
        cfg = load_config()
    except Exception:
        return ""
    if not cfg.system.access_enabled:
        return (
            "\n\nSYSTEM ACCESS is currently DISABLED: you cannot touch the machine "
            "right now (no screenshot, mouse, keyboard, volume, window or power "
            "control). If the user asks, tell them to enable it in Settings → "
            "System access."
        )
    parts: list[str] = [
        "\n\nSYSTEM ACCESS is ENABLED. These are YOUR real abilities right now — "
        "when the user asks whether you can access their system, answer YES and "
        "describe these in the present tense (never hypothetically):",
        "• take a screenshot of the primary monitor (real PNG)",
        "• move / click / double-click / scroll the mouse",
        "• type text and press keys (real SendInput events)",
        "• read the foreground window and minimise / maximise / restore / move it",
        "• send media keys (play-pause, next, previous, stop) and hardware volume keys",
        "• lock the workstation, sleep, shut down (with cancel), launch files/URLs/apps",
        "• run shell commands (workflow 'system' steps)",
        f"• every action is written to the audit log ({state_dir() / 'system-audit.jsonl'})",
    ]
    # Live readings — real values, injected per request.
    live: list[str] = []
    try:
        from datetime import datetime

        now = datetime.now()
        live.append(f"current time: {now.strftime('%A, %Y-%m-%d %H:%M')} (local)")
    except Exception:
        pass
    try:
        vol = volume_get()
        live.append(
            f"master volume: {round(vol * 100)}%" if vol is not None else "master volume: unavailable"
        )
    except Exception:
        pass
    try:
        win = foreground_window()
        if win.get("title"):
            live.append(f"foreground window: {win['title']}")
        else:
            live.append("foreground window: (none focused)")
    except Exception:
        pass
    v = _vitals()
    if v.get("cpu_name"):
        live.append(f"CPU: {v['cpu_name']}")
    if v.get("ram"):
        ram = v["ram"]
        live.append(
            f"RAM: {ram['used'] / 2**30:.1f} / {ram['total'] / 2**30:.1f} GB in use ({ram['percent']:.0f}%)"
        )
    if v.get("disk"):
        d = v["disk"]
        live.append(
            f"disk {d['drive']}: {d['used'] / 2**30:.0f} / {d['total'] / 2**30:.0f} GB used ({d['percent']:.0f}%)"
        )
    if v.get("uptime_s") is not None:
        s = int(v["uptime_s"])
        live.append(f"system uptime: {s // 86400}d {(s % 86400) // 3600}h {(s % 3600) // 60}m")
    if v.get("battery"):
        b = v["battery"]
        live.append(f"battery: {b['percent']}%{' (plugged in)' if b['plugged_in'] else ''}")
    if v.get("os"):
        live.append(f"OS: {v['os']}")
    if v.get("hostname"):
        live.append(f"hostname: {v['hostname']}")
    if live:
        parts.append(
            "\nLIVE SYSTEM STATE (real readings, right now — use these exact "
            "values when the user asks about the machine or its specs):"
        )
        parts.extend(f"• {line}" for line in live)
    return "\n".join(parts)
