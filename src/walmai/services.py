"""Service supervision for the WalmAI desktop shell.

``ensure_services()`` starts (hidden) the WalmAI API server and the HUD
frontend when they are not already running, auto-picking free ports when other
apps (OpenJarvis, OpenUltron, anything) hold the defaults.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # .../walmai
# The WalmAI interface IS the OpenUltron-style UI (React 19 + Vite + Tailwind 4,
# zinc/slate + cyan, Chakra Petch). Lives in frontend/ — see
# specs/002-ui-ultron-interface. (app/ is the retired unslop prototype.)
FRONTEND = ROOT / "frontend"
NOWIN = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

#: True inside a PyInstaller-frozen build (the installed .exe). The frozen app
#: re-launches *itself* with ``--walmai-serve`` to run the API server, and the
#: server serves the built UI directly — there is no Node/Vite to spawn.
FROZEN = bool(getattr(sys, "frozen", False))


def server_command(port: int) -> list[str]:
    """Command that starts the WalmAI API server (frozen-aware).

    Source checkout: ``python -m walmai serve``. Frozen exe: re-launch the
    exe itself with ``--walmai-serve`` (a frozen interpreter cannot run -m).
    """
    if FROZEN:
        return [sys.executable, "--walmai-serve", "--port", str(port)]
    return [sys.executable, "-m", "walmai", "serve", "--port", str(port)]


def desktop_command() -> list[str]:
    """Command that starts the desktop shell (frozen-aware).

    Source checkout: the venv's console-less pythonw + module. Frozen exe:
    the exe itself (it owns the window, tray and orb — no pythonw exists in
    an installed build).
    """
    if FROZEN:
        return [sys.executable]
    return [str(ROOT / ".venv" / "Scripts" / "pythonw.exe"), "-m", "walmai.desktop"]

CHILDREN: list[subprocess.Popen] = []


def _port_open(port: int, host: str = "127.0.0.1") -> bool:
    import socket

    try:
        with socket.create_connection((host, port), 0.4):
            return True
    except OSError:
        return False


def _find_free_port(first: int, host: str = "127.0.0.1") -> int:
    for port in range(first, first + 50):
        if not _port_open(port, host):
            return port
    return first


def _is_walmai_api(port: int) -> bool:
    try:
        import httpx

        r = httpx.get(f"http://127.0.0.1:{port}/v1/walmai/info", timeout=2)
        return r.status_code == 200 and "walmai" in r.text
    except Exception:
        return False


def _is_hud(port: int) -> bool:
    try:
        import httpx

        r = httpx.get(f"http://127.0.0.1:{port}/", timeout=2)
        return r.status_code == 200
    except Exception:
        return False


#: Single-generation rotation cap for the services log (bytes).
_LOG_MAX_BYTES = 20 * 1024 * 1024


def services_log():
    from walmai.config import state_dir

    p = state_dir() / "desktop-services.log"
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        if p.exists() and p.stat().st_size > _LOG_MAX_BYTES:
            p.replace(p.with_name(p.name + ".old"))  # rotate, keep one generation
    except OSError:
        pass
    return open(p, "ab")  # noqa: SIM115 — lives as long as the children


def ensure_services(verbose: bool = False) -> tuple[int, int]:
    """Start the API server + HUD frontend. Returns ``(api_port, hud_port)``."""
    from walmai.config import load_config

    cfg = load_config()
    out = services_log()

    # ---- API server ----------------------------------------------------
    # Reuse an already-running WalmAI server when possible.
    api_port = cfg.server.port
    state = _read_walmai_state()
    if state and _is_walmai_api(state.get("port", -1)):
        api_port = state["port"]
    elif not _is_walmai_api(api_port):
        if _port_open(api_port):
            api_port = _find_free_port(api_port)
        CHILDREN.append(
            subprocess.Popen(
                server_command(api_port),
                cwd=str(ROOT),
                stdout=out,
                stderr=out,
                creationflags=NOWIN,
            )
        )
        if verbose:
            print(f"Started WalmAI server on port {api_port}")
        # wait for it
        for _ in range(180):
            if _is_walmai_api(api_port):
                break
            time.sleep(1)

    # ---- HUD frontend ----------------------------------------------------
    # Frozen build: the API server already serves the built UI (serve_cmd
    # mounts frontend/dist), so there is no Vite process to start — the HUD
    # *is* the API port. Source checkout: run the Vite dev server as before.
    if FROZEN:
        return api_port, api_port
    hud_port = cfg.server.hud_port
    if not _port_open(hud_port):
        CHILDREN.append(
            subprocess.Popen(
                _npm_command(hud_port),
                cwd=str(FRONTEND),
                stdout=out,
                stderr=out,
                creationflags=NOWIN,
                env={**os.environ, "OPENJARVIS_VITE_PROXY_TARGET": f"http://127.0.0.1:{api_port}"},
            )
        )
        if verbose:
            print(f"Started HUD on port {hud_port}")
        for _ in range(120):
            if _port_open(hud_port):
                break
            time.sleep(1)

    return api_port, hud_port


def _read_walmai_state() -> dict | None:
    from walmai.serve_cmd import read_state

    return read_state()


def current_api_port() -> int:
    """The port the live WalmAI server reports (state file), else config.

    The desktop shell's voice toggles and the always-listening watchdog talk
    to the SERVER process over HTTP — the engine (and therefore the agent
    that performs commands) lives there, not in the shell. The server may
    have bound a different port than the config default (in-use fallback),
    so the state file wins when it exists.
    """
    from walmai.config import load_config

    state = _read_walmai_state()
    if state and state.get("port"):
        try:
            return int(state["port"])
        except (TypeError, ValueError):
            pass
    return int(load_config().server.port)


def _npm_command(port: int) -> list[str]:
    """Command that starts the HUD dev server.

    Calls Vite's CLI through node directly instead of ``npm run dev``: the npm
    .cmd shims on Windows interact badly with Python's ``shell=True`` quoting
    (cmd.exe quote-stripping mangles ``"npm.cmd" ...``), and going straight to
    ``node vite.js`` is also faster and has no engine-strict surprises.
    """
    import shutil

    node = shutil.which("node") or "node"
    vite_js = FRONTEND / "node_modules" / "vite" / "bin" / "vite.js"
    return [
        node, str(vite_js),
        "--host", "127.0.0.1",
        "--port", str(port),
        "--strictPort",
    ]


def frontend_dependencies_installed() -> bool:
    return (FRONTEND / "node_modules").exists()


def stop_services() -> None:
    """Terminate everything this shell started."""
    try:
        import psutil

        for p in CHILDREN:
            try:
                parent = psutil.Process(p.pid)
                for child in parent.children(recursive=True):
                    child.terminate()
                parent.terminate()
            except psutil.Error:
                pass
    except ImportError:
        for p in CHILDREN:
            try:
                p.terminate()
            except OSError:
                pass
    CHILDREN.clear()


def stop_server_process() -> bool:
    """Stop the WalmAI API server via its pid state file. True if stopped."""
    from walmai.serve_cmd import read_state

    state = read_state()
    if not state:
        return False
    try:
        import psutil

        pid = state.get("pid")
        if pid:
            proc = psutil.Process(pid)
            for child in proc.children(recursive=True):
                child.terminate()
            proc.terminate()
            return True
    except ImportError:
        pass
    except Exception:
        return False
    return False


# ---------------------------------------------------------------------------
# Autostart (Windows registry Run key)
# ---------------------------------------------------------------------------


def set_autostart(on: bool) -> None:
    if os.name != "nt":
        return
    import winreg

    # Frozen-aware: an installed build autostarts its own exe, a source
    # checkout the venv's pythonw. Quoted so spaces in paths survive.
    quoted = " ".join(f'"{part}"' for part in desktop_command())
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if on:
            winreg.SetValueEx(k, "WalmAI", 0, winreg.REG_SZ, quoted)
        else:
            try:
                winreg.DeleteValue(k, "WalmAI")
            except FileNotFoundError:
                pass


def autostart_on() -> bool:
    if os.name != "nt":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "WalmAI")
            return True
    except OSError:
        return False
