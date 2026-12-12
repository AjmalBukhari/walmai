"""WalmAI desktop app — native window + Ultron orb + tray.

Entry: ``pythonw -m walmai.desktop`` (or ``Start WalmAI.cmd``).

The desktop experience, in three pieces:

* **Native window** — pywebview (Edge Chromium / WebView2 on Windows). A real
  app window, not a browser tab: titled with the user's AI name, showing the
  WalmAI app (chat / voice / settings).
* **Overlay circle** — Ultron's orb, ported (``orb_widget.py``): the churning
  red web with the AI's name under it. Click opens the app, drag moves it.
* **Tray** — right-click menu: open the app, rename the AI, voice mode,
  start with Windows, quit.

First run without an AI name triggers the WalmAI setup flow before anything
else appears.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time

ROOT = __import__("pathlib").Path(__file__).resolve().parents[2]


def _venv_script(name: str) -> str:
    scripts = ROOT / ".venv" / "Scripts"
    return str(scripts / f"{name}.exe") if scripts.exists() else name


def _spawn_console(args: list[str]) -> None:
    """Run a CLI command in its own window (interactive helpers)."""
    if os.name == "nt":
        subprocess.Popen(["cmd", "/k", _venv_script(args[0]), *args[1:]], cwd=str(ROOT))
    else:
        subprocess.Popen(args, cwd=str(ROOT))


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    no_open = "--no-open" in argv or "--hidden" in argv

    # ---- 1. The WalmAI flow: first-run name setup -------------------------
    from walmai import branding

    if not branding.is_setup():
        if sys.stdin.isatty():
            from walmai import namesetup

            namesetup.run_setup_cli()
        else:
            branding.set_name("WalmAI")  # headless fallback; rename later

    name = branding.get_name()

    # ---- 2. Services: API server + app frontend ---------------------------
    from walmai import services

    api_port, hud_port = services.ensure_services()
    app_url = f"http://127.0.0.1:{hud_port}/"

    stop_event = threading.Event()

    # ---- 3. Overlay circle: Ultron's orb ---------------------------------
    from walmai.orb_widget import OrbWidget

    orb = OrbWidget(name, on_open=lambda: _show_window(win_ref[0]), on_hide=None)
    orb_thread = threading.Thread(target=orb.run, daemon=True, name="orb")
    orb_thread.start()

    # State bridge: the orb reacts to the server's voice-loop states
    # (thinking/speaking/hearing) written to ~/.walmai/orb-state.json.
    from walmai import orb_state

    orb_state.watch(orb)

    # ---- 4. Tray ---------------------------------------------------------
    tray_ref: list = []

    def open_app() -> None:
        _show_window(win_ref[0])

    def rename_ai() -> None:
        _spawn_console(["walmai", "name"])

    def voice_mode() -> None:
        _spawn_console(["walmai", "voice"])

    def toggle_autostart() -> None:
        services.set_autostart(not services.autostart_on())

    def quit_app() -> None:
        stop_event.set()
        orb.stop()
        tray = tray_ref[0] if tray_ref else None
        if tray:
            tray.stop()

    try:
        import pystray
        from PIL import Image

        from walmai.desktop_icon import make_tray_icon

        icon_img = make_tray_icon(64, "#e0763a", name[:1] or "W")
        menu = pystray.Menu(
            pystray.MenuItem(f"Open {name}", open_app, default=True),
            pystray.MenuItem("Change AI name…", rename_ai),
            pystray.MenuItem("Voice mode", voice_mode),
            pystray.MenuItem(
                "Start with Windows",
                toggle_autostart,
                checked=lambda item: services.autostart_on(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", quit_app),
        )
        tray = pystray.Icon("walmai", icon_img, f"{name} — WalmAI", menu)
        tray_ref.append(tray)
        threading.Thread(target=tray.run, daemon=True, name="tray").start()
    except Exception:
        pass  # headless: no tray, fine

    # ---- 5. Native window (pywebview) --------------------------------------
    win_ref: list = []

    def _show_window(win) -> None:
        try:
            if win is None:
                import webbrowser

                webbrowser.open(app_url)
                return
            win.restore()
            win.show()
        except Exception:
            pass

    try:
        import webview

        win = webview.create_window(
            title=name,
            url=app_url,
            width=1180,
            height=780,
            min_size=(900, 600),
            resizable=True,
            on_top=False,
            text_select=True,
            hidden=no_open,
        )
        win_ref.append(win)
        win.events.closed += lambda: quit_app()
        webview.start()  # blocks until the window closes
    except Exception:
        # No webview available: fall back to the default browser.
        import webbrowser

        if not no_open:
            webbrowser.open(app_url)
        while not stop_event.is_set():
            time.sleep(0.5)
    finally:
        services.stop_services()


if __name__ == "__main__":
    main()
