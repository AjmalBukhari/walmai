"""WalmAI desktop app — native window + Ultron orb + tray.

Entry: ``pythonw -m walmai.desktop`` (or ``Start WalmAI.cmd``).

The desktop experience, in three pieces:

* **Native window** — pywebview (Edge Chromium / WebView2 on Windows). A real
  app window, not a browser tab: titled with the user's AI name, showing the
  WalmAI app (chat / voice / settings).
* **Overlay circle** — WalmAI orb (``orb_widget.py``): the churning
  red web with the AI's name under it. Fixed at the TOP CENTRE of the screen;
  click opens the app.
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


def _listen_decision(always_on: bool, running: bool, stopped_reason: str, owned: bool = False) -> str:
    """What the always-listening watchdog should do right now.

    ``start`` — the loop should be running but is not, and its last stop was
    NOT a deliberate user stop (a failure/crash: retry, so a re-plugged mic or
    a returned provider recovers on its own). ``stop`` — always-listening was
    turned off while a loop THIS watchdog started is running (a user-managed
    loop is never killed behind their back). ``none`` — nothing to do.
    """
    if not always_on:
        return "stop" if (running and owned) else "none"
    if running:
        return "none"
    from walmai.conversation import is_explicit_stop

    return "start" if not is_explicit_stop(stopped_reason) else "none"


class _WindowApi:
    """JS bridge for the custom frameless window chrome (Windows only).

    Exposed to the frontend as ``window.pywebview.api``:

    * ``win_minimize`` / ``win_maximize`` / ``win_close`` — caption buttons
    * ``win_drag`` — title-bar drag via the WM_NCLBUTTONDOWN + HTCAPTION trick
    * ``win_hit_test(x, y)`` — edge-resize: client coords → which border is
      under the pointer → synthetic WM_NCLBUTTONDOWN with the matching
      HTLEFT/HTTOP/... code so Windows runs its real sizing loop.

    All methods fail silently: the UI degrades to browser-like behaviour
    (no chrome) instead of raising into the JS console.
    """

    def __init__(self, win_ref: list) -> None:
        self._win_ref = win_ref
        self._win = None

    def attach(self, win) -> None:
        self._win = win

    # -- caption buttons ---------------------------------------------------

    def win_minimize(self) -> None:
        try:
            import ctypes

            hwnd = self._hwnd(self._win)
            if hwnd:
                # WM_SYSCOMMAND + SC_MINIMIZE — the real caption-button path,
                # works regardless of pywebview's window-state bookkeeping.
                ctypes.windll.user32.PostMessageW(hwnd, 0x0112, 0xF020, 0)
            else:
                self._win.minimize()
        except Exception:
            pass

    def win_maximize(self) -> None:
        """Toggle maximise/restore natively (ShowWindow SW_MAXIMIZE/SW_RESTORE).

        pywebview's own maximize() can leave a frameless WinForms window stuck
        (its WindowState bookkeeping drifts from the real window), so the
        toggle is driven by the OS: IsZoomed decides which direction to go.
        """
        try:
            import ctypes

            hwnd = self._hwnd(self._win)
            if hwnd:
                user32 = ctypes.windll.user32
                user32.ShowWindow(hwnd, 9 if user32.IsZoomed(hwnd) else 3)
            else:
                self._win.maximize()
        except Exception:
            pass

    def win_is_maximized(self) -> bool:
        """True when the native window is zoomed (maximised)."""
        try:
            import ctypes

            hwnd = self._hwnd(self._win)
            return bool(hwnd and ctypes.windll.user32.IsZoomed(hwnd))
        except Exception:
            return False

    def win_close(self) -> None:
        try:
            self._win.destroy()
        except Exception:
            pass

    # -- Win32 drag / resize ------------------------------------------------

    @staticmethod
    def _hwnd(win) -> int:
        """HWND of the native window as a plain int.

        pywebview's WinForms ``native.Handle`` is a pythonnet ``IntPtr`` —
        ``int()`` on it raises TypeError, so convert via ToInt64() first.
        (This silently killed drag/minimize/maximize before: every caller
        wraps in ``except Exception: pass``.)
        """
        try:
            native = getattr(win, "native", None)
            handle = getattr(native, "Handle", None)
            if handle is None:
                return 0
            to_int64 = getattr(handle, "ToInt64", None)
            if callable(to_int64):
                return int(to_int64())
            return int(handle)
        except Exception:
            return 0

    def win_drag(self) -> None:
        """Begin a native title-bar drag (moves + snap layouts work)."""
        try:
            import ctypes

            win = self._win
            if win is None:
                return
            hwnd = self._hwnd(win)
            if not hwnd:
                return
            WM_NCLBUTTONDOWN = 0x00A1
            HTCAPTION = 0x02
            ctypes.windll.user32.PostMessageW(hwnd, WM_NCLBUTTONDOWN, HTCAPTION, 0)
        except Exception:
            pass

    def win_hit_test(self, x: float, y: float) -> None:
        """Edge-resize hit test in client coordinates (x, y).

        When the point sits within the resize margin of a window border, a
        synthetic WM_NCLBUTTONDOWN with the matching HT edge code is posted so
        Windows starts its real modal sizing loop.
        """
        try:
            import ctypes
            from ctypes import wintypes

            win = self._win
            if win is None:
                return
            hwnd = self._hwnd(win)
            if not hwnd:
                return
            user32 = ctypes.windll.user32

            pt = wintypes.POINT(int(x), int(y))
            if not user32.ClientToScreen(hwnd, ctypes.byref(pt)):
                return
            rect = wintypes.RECT()
            if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                return

            margin = 8
            sx, sy = pt.x, pt.y
            on_left = sx - rect.left <= margin
            on_right = rect.right - sx <= margin
            on_top = sy - rect.top <= margin
            on_bottom = rect.bottom - sy <= margin

            code = None
            if on_top and on_left:
                code = 0x0D  # HTTOPLEFT
            elif on_top and on_right:
                code = 0x0E  # HTTOPRIGHT
            elif on_bottom and on_left:
                code = 0x10  # HTBOTTOMLEFT
            elif on_bottom and on_right:
                code = 0x11  # HTBOTTOMRIGHT
            elif on_left:
                code = 0x0A  # HTLEFT
            elif on_right:
                code = 0x0B  # HTRIGHT
            elif on_top:
                code = 0x0C  # HTTOP
            elif on_bottom:
                code = 0x0F  # HTBOTTOM
            if code is not None:
                WM_NCLBUTTONDOWN = 0x00A1
                user32.PostMessageW(hwnd, WM_NCLBUTTONDOWN, code, 0)
        except Exception:
            pass


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    no_open = "--no-open" in argv or "--hidden" in argv

    # ---- 1. The WalmAI flow: first-run name setup -------------------------
    from walmai import branding

    if not branding.is_setup():
        if sys.stdin is not None and sys.stdin.isatty():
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
    # Shared window handle: the orb, tray and update worker all reach the
    # pywebview window through this list (populated once the window exists).
    win_ref: list = []
    tray_ref: list = []

    # ---- 2b. Server-call helpers (voice toggles + always-listening) --------
    # Defined BEFORE the watchdog/orb threads so every background thread can
    # safely reference them from its first iteration.

    from walmai import hotkeys as hotkeys_mod

    def _server_call(method: str, path: str, body: dict | None = None) -> dict | None:
        """Call the WalmAI server's own API; return the JSON body (None on
        failure). The voice loops live in the SERVER process — that's where
        the engine (and the agent that performs commands) is configured — so
        tray toggles steer the server, never the shell."""
        try:
            import httpx

            url = f"http://127.0.0.1:{services.current_api_port()}{path}"
            r = httpx.get(url, timeout=5) if method == "get" else httpx.post(url, json=body or {}, timeout=15)
            if r.status_code >= 400:
                return None
            return r.json()
        except Exception:
            return None

    def _voice_running(kind: str) -> bool:
        """kind: ``wake`` | ``conversation`` — live status from the server."""
        st = _server_call("get", f"/v1/walmai/{kind}/status")
        return bool(st and st.get("running"))

    def _tray_notify(title: str, msg: str) -> None:
        try:
            tray = tray_ref[0] if tray_ref else None
            if tray is not None:
                tray.notify(msg, title)
        except Exception:
            pass

    def toggle_wake_word() -> None:
        """Tray toggle: start/stop the offline wake-word listener (server-side —
        its activation answers through the live engine, which only the server
        process has)."""
        if _voice_running("wake"):
            _server_call("post", "/v1/walmai/wake/stop")
        elif _server_call("post", "/v1/walmai/wake/start", {}) is None:
            _tray_notify(
                "Wake-word listening",
                "Could not start — check Settings → Identity (openwakeword + model).",
            )

    def toggle_conversation() -> None:
        """Tray toggle: start/stop the hands-free conversation loop (server-side)."""
        if _voice_running("conversation"):
            _server_call("post", "/v1/walmai/conversation/stop")
        elif _server_call("post", "/v1/walmai/conversation/start", {"max_minutes": 0}) is None:
            _tray_notify("Conversation mode", "Could not start — is the WalmAI server running?")

    def toggle_always_listening() -> None:
        """Tray toggle: the mic stays hot — the AI hears every utterance and
        acts on it. The always-listening watchdog starts/stops the server-side
        conversation loop to match; a deliberate stop (stop phrase, tray, API)
        is respected until the user starts it again."""
        try:
            from walmai.config import load_config, save_config

            cfg = load_config()
            cfg.desktop.always_listening = not cfg.desktop.always_listening
            save_config(cfg)
        except Exception:
            pass

    def _always_listening_on() -> bool:
        try:
            from walmai.config import load_config

            return bool(load_config().desktop.always_listening)
        except Exception:
            return False

    # ---- 3. Overlay circle: WalmAI orb ----------------------------------
    from walmai.orb_widget import OrbWidget

    orb = OrbWidget(name, on_open=lambda: _show_window(win_ref[0]), on_hide=None)
    orb_thread = threading.Thread(target=orb.run, daemon=True, name="orb")
    orb_thread.start()

    # State bridge: the orb reacts to the server's voice-loop states
    # (thinking/speaking/hearing) written to ~/.walmai/orb-state.json.
    from walmai import orb_state

    orb_state.watch(orb)

    # Name bridge: keep the orb's label in sync when the AI is renamed from
    # any process (Settings UI, ``walmai name``, setup flow) — file-backed,
    # so a 1 Hz poll picks the change up wherever it happened.
    def _watch_name() -> None:
        last = [name]
        while not stop_event.is_set():
            try:
                cur = branding.get_name()
                if cur and cur != last[0]:
                    last[0] = cur
                    orb.set_label(cur)
            except Exception:
                pass
            time.sleep(1.0)

    threading.Thread(target=_watch_name, daemon=True, name="orb-name-watch").start()

    # Colour bridge: the orb follows the configured theme colour
    # (desktop.orb_color) — file-backed config, 1 Hz poll, so a change made
    # from the Settings UI recolours the overlay within a second.
    def _watch_orb_color() -> None:
        last: list = [None]
        while not stop_event.is_set():
            try:
                from walmai.config import load_config as _lc

                cur = (_lc().desktop.orb_color or "").strip().lower()
                if cur and cur != last[0]:
                    last[0] = cur
                    orb.set_theme_color(cur)
            except Exception:
                pass
            time.sleep(1.0)

    threading.Thread(target=_watch_orb_color, daemon=True, name="orb-color-watch").start()

    # ---- 3.4b Always-listening watchdog ------------------------------------
    # With desktop.always_listening on (the default), the mic stays hot: this
    # thread keeps the server-side conversation loop running — it starts the
    # loop at boot, resurrects it after failures (a re-plugged mic, a provider
    # that came back), and stops it the moment the setting is turned off.
    # `owned` tracks that the loop was started BY this watchdog, so a
    # user-managed loop is never killed behind the user's back. A deliberate
    # stop (stop phrase / tray / API) is respected: no resurrection.
    def _watch_always_listening() -> None:
        wait_s = 5.0
        starts = 0
        owned = False
        last_running = False
        while not stop_event.is_set():
            always_on = _always_listening_on()
            st = _server_call("get", "/v1/walmai/conversation/status")
            if st is None:
                # Server booting or restarting — back off gently and retry.
                wait_s = min(wait_s * 2, 30.0)
                if stop_event.wait(wait_s):
                    return
                continue
            running = bool(st.get("running"))
            if not running:
                owned = False
            action = _listen_decision(always_on, running, str(st.get("stopped_reason", "")), owned)
            if action == "start":
                res = _server_call("post", "/v1/walmai/conversation/start", {"max_minutes": 0})
                if res is None:
                    wait_s = min(wait_s * 2, 30.0)  # server not answering yet
                else:
                    owned = True
                    starts += 1
                    # Exponential retry backoff for a dead mic (the loop stops
                    # itself after 5 failures): 5 → 10 → 20 → 40 → 60 s cap.
                    wait_s = min(60.0, 5.0 * (2 ** min(starts, 4)))
            elif action == "stop":
                _server_call("post", "/v1/walmai/conversation/stop")
                owned = False
                starts = 0
                wait_s = 5.0
            else:
                if running and last_running:
                    starts = 0  # sustained: genuinely healthy
                wait_s = 5.0
            last_running = running
            if stop_event.wait(wait_s):
                return

    threading.Thread(target=_watch_always_listening, daemon=True, name="always-listen").start()

    # ---- 3.5 Self-update worker -------------------------------------------
    # Checks the user's GitHub repo every update.check_interval_min (and once
    # at boot). When a newer version shows up — or an apply was queued from
    # Settings / the CLI — it downloads, validates, swaps code, re-syncs
    # dependencies and restarts the services; a failed finalize rolls back
    # from the backup generation. The updater never takes the shell down.
    def _watch_updates() -> None:
        from walmai import update_cmd
        from walmai.config import load_config as _lc

        first = True
        while not stop_event.is_set():
            interval = 1800
            try:
                interval = max(60, _lc().update.check_interval_min * 60)
            except Exception:
                pass
            if not first and stop_event.wait(interval):
                return
            first = False
            try:
                cfg = _lc()
                repo = update_cmd.resolve_repo(None, cfg.update.repo)
                info = update_cmd.check_update(repo)
                req = update_cmd.consume_request()
                status = update_cmd.record_check(info)
                want = bool(req and req.get("action") == "apply") or (
                    cfg.update.auto_apply and info.get("available")
                )
                if want and info.get("available"):
                    status["last_action"] = {"at": time.time(), "action": "apply", "running": True}
                    update_cmd.write_status(status)
                    res = update_cmd.perform_update()
                    if res.get("ok"):
                        detail = f"{res.get('swapped')} files swapped; services restarting"
                        try:
                            services.stop_server_process()
                            services.stop_services()
                            _new_api, _new_hud = services.ensure_services()
                            # If the HUD re-bound to a different port, point the
                            # live window at it so the UI never goes stale.
                            if _new_hud != hud_port and win_ref:
                                try:
                                    win_ref[0].load_url(f"http://127.0.0.1:{_new_hud}/")
                                except Exception:
                                    pass
                        except Exception as exc:  # restart issue is reportable, not fatal
                            detail += f"; service restart issue: {exc}"
                        status["last_action"] = {
                            "at": time.time(), "action": "apply", "ok": True,
                            "to": res.get("to"), "detail": detail,
                        }
                    else:
                        status["last_action"] = {
                            "at": time.time(), "action": "apply", "ok": False,
                            "error": res.get("error"), "rollback": res.get("rollback"),
                        }
                update_cmd.write_status(status)
            except Exception:
                pass  # the updater must never take the shell down

    threading.Thread(target=_watch_updates, daemon=True, name="update-watch").start()

    # ---- 4. Tray ---------------------------------------------------------

    def open_app() -> None:
        _show_window(win_ref[0])

    def rename_ai() -> None:
        _spawn_console(["walmai", "name"])

    def voice_mode() -> None:
        _spawn_console(["walmai", "voice"])

    def toggle_autostart() -> None:
        services.set_autostart(not services.autostart_on())

    def toggle_click_through() -> None:
        """Tray toggle: mouse clicks pass through the orb to the desktop (DeskDive HUD exclusion)."""
        try:
            from walmai.config import load_config, save_config

            cfg = load_config()
            cfg.desktop.orb_click_through = not cfg.desktop.orb_click_through
            save_config(cfg)
            orb.set_click_through(cfg.desktop.orb_click_through)
        except Exception:
            pass

    def _orb_click_through_on() -> bool:
        try:
            from walmai.config import load_config

            return bool(load_config().desktop.orb_click_through)
        except Exception:
            return False

    def quit_app() -> None:
        stop_event.set()
        orb.stop()
        try:
            from walmai import hotkeys as _hotkeys
            from walmai import wake_word as _wake

            _hotkeys.stop()
            _wake.stop()
        except Exception:
            pass
        tray = tray_ref[0] if tray_ref else None
        if tray:
            tray.stop()

    try:
        import pystray
        from PIL import Image

        from walmai.desktop_icon import make_tray_icon

        icon_img = make_tray_icon(64, "#e0763a", name[:1] or "W")
        # The two CLI-backed helpers (name, voice) need the ``walmai`` console
        # script — source checkouts only. A frozen build has no CLI; both are
        # fully available in Settings, so the frozen tray simply omits them.
        cli_items = (
            [
                pystray.MenuItem("Change AI name…", rename_ai),
                pystray.MenuItem("Voice mode", voice_mode),
            ]
            if not services.FROZEN
            else []
        )
        menu = pystray.Menu(
            pystray.MenuItem(f"Open {name}", open_app, default=True),
            *cli_items,
            pystray.MenuItem(
                "Always listening (act on your voice)",
                toggle_always_listening,
                checked=lambda item: _always_listening_on(),
            ),
            pystray.MenuItem(
                "Wake-word listening",
                toggle_wake_word,
                checked=lambda item: _voice_running("wake"),
            ),
            pystray.MenuItem(
                "Conversation mode",
                toggle_conversation,
                checked=lambda item: _voice_running("conversation"),
            ),
            pystray.MenuItem(
                "Orb click-through",
                toggle_click_through,
                checked=lambda item: _orb_click_through_on(),
            ),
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

    # ---- 4b. Global hotkey: configured combo brings WalmAI to the front -----
    def _hotkey_activate() -> None:
        try:
            _show_window(win_ref[0])
        except Exception:
            pass

    try:
        from walmai.config import load_config as _load_cfg

        combo = _load_cfg().desktop.hotkey or hotkeys_mod.DEFAULT_HOTKEY
    except Exception:
        combo = hotkeys_mod.DEFAULT_HOTKEY
    hotkeys_mod.start(on_activate=_hotkey_activate, hotkey=combo)

    # ---- 5. Native window (pywebview) --------------------------------------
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

        window_api = _WindowApi(win_ref)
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
            frameless=os.name == "nt",
            js_api=window_api,
        )
        window_api.attach(win)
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
