"""The WalmAI overlay circle — Ultron's orb, ported.

A churning web of nodes on a sphere, each wired to its nearest neighbours,
with synapses firing along the strands, a white-hot core and a soft haze —
pre-rendered as a seamless loop, exactly like OpenUltron's floating orb
(`ultron_desktop.py`). The AI's name sits under the orb.

States drive the colour and intensity:
  idle      — dim ember, slow turn
  hearing   — the web churns harder, more sparks
  thinking  — amber, fastest churn
  speaking  — bright red
  paused/error/starting — muted

Click = open the app. Drag = move. Right-click = menu. Esc = hide.
"""

from __future__ import annotations

import queue
import threading
import time

import numpy as np

_MESH: dict = {}

# Ultron's state colours, verbatim — the orb *is* Ultron's circle. These are
# the DEFAULTS; the live orb derives its state colours from the configured
# theme colour (``desktop.orb_color``) via ``theme_colors`` below.
COLORS: dict[str, tuple[int, int, int]] = {
    "idle": (255, 40, 30),
    "hearing": (255, 70, 50),
    "thinking": (255, 150, 30),
    "speaking": (255, 30, 20),
    "paused": (110, 110, 110),
    "error": (180, 0, 200),
    "starting": (110, 110, 110),
}
ACTIVE = ("hearing", "thinking", "speaking")

# The see-through key colour of the overlay window (``-transparentcolor``).
# Windows tkinter does not reliably honour a PhotoImage alpha channel, so the
# transparency is done the robust way: every near-black background pixel of a
# rendered frame is mapped to EXACTLY this RGB, which the window then makes
# see-through (and click-through).
KEY_RGB: tuple[int, int, int] = (1, 2, 3)  # #010203


def parse_hex_rgb(hexstr: str) -> tuple[int, int, int] | None:
    """Parse ``#rrggbb`` (or ``rrggbb``) into an RGB triple, or None."""
    import re as _re

    m = _re.match(r"^#?([0-9a-fA-F]{6})$", (hexstr or "").strip())
    if not m:
        return None
    v = int(m.group(1), 16)
    return ((v >> 16) & 255, (v >> 8) & 255, v & 255)


def theme_colors(base: tuple[int, int, int]) -> dict[str, tuple[int, int, int]]:
    """Derive the seven orb state colours from one theme colour.

    Same shape as the classic Ultron palette: dim idle, brighter hearing,
    amber-blended thinking, brightest speaking, muted paused/starting,
    purple error — but every warm state follows the user's theme colour.
    """

    def scale(f: float) -> tuple[int, int, int]:
        return tuple(min(255, max(0, int(c * f))) for c in base)  # type: ignore[return-value]

    def mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
        return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))  # type: ignore[return-value]

    amber = (255, 150, 30)
    return {
        "idle": scale(0.85),
        "hearing": scale(1.05),
        "thinking": mix(base, amber, 0.45),
        "speaking": scale(1.2),
        "paused": (110, 110, 110),
        "error": (180, 0, 200),
        "starting": (110, 110, 110),
    }


def _mesh(shell: int = 260, inner: int = 80, links: int = 3):
    """Nodes on and inside a sphere, each wired to its nearest neighbours."""
    if not _MESH:
        rng = np.random.default_rng(7)
        i = np.arange(shell)
        y = 1 - i / (shell - 1) * 2
        ring = np.sqrt(1 - y * y)
        a = np.pi * (3 - np.sqrt(5)) * i
        shell_pts = np.stack([np.cos(a) * ring, y, np.sin(a) * ring], 1) * rng.uniform(
            0.72, 1.04, (shell, 1)
        )
        d = rng.normal(size=(inner, 3))
        inner_pts = (
            d
            / np.linalg.norm(d, axis=1, keepdims=True)
            * (0.08 + rng.random((inner, 1)) ** 0.7 * 0.6)
        )
        pts = np.concatenate([shell_pts, inner_pts]).astype(np.float32)
        dist = ((pts[:, None] - pts[None]) ** 2).sum(-1)
        np.fill_diagonal(dist, 9)
        near = np.argsort(dist, 1)[:, :links]
        edges = np.array(
            sorted({(min(a, b), max(a, b)) for a, row in enumerate(near) for b in row})
        )
        _MESH.update(
            pts=pts,
            edges=edges,
            seed=rng.random(len(pts)).astype(np.float32) * 6.283,
            sparks=np.stack([rng.integers(0, len(edges), 40), rng.random(40)], 1),
        )
    return _MESH


def orb_frames(rgb, size: int = 96, n: int = 48, active: bool = False):
    """The orb as *n* seamlessly looping frames (one full turn over n)."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter

    m = _mesh()
    pts, edges, seed, sparks = m["pts"], m["edges"], m["seed"], m["sparks"]
    big = size * 3
    c = big / 2
    col = np.array(rgb, np.float32)
    hot = np.array([255, 200, 170], np.float32)
    frames = []
    for i in range(n):
        th = 2 * np.pi * i / n
        R = big * 0.30 * (1 + 0.10 * np.sin(th) + (0.06 if active else 0))
        px, py, pz = pts[:, 0], pts[:, 1], pts[:, 2]
        k = (
            1
            + 0.2 * np.sin(px * 5.2 + th) * np.cos(py * 4.1 - th)
            + 0.13 * np.sin(pz * 6.3 + py * 2 + 2 * th)
            + (0.08 * np.sin(4 * th + seed * 3) if active else 0)
        )
        sw = th + 0.7 * np.sin(th + py * 2.4)
        x0, y0, z0 = px * k, py * k, pz * k
        x1 = x0 * np.cos(sw) + z0 * np.sin(sw)
        z1 = -x0 * np.sin(sw) + z0 * np.cos(sw)
        y2 = y0 * np.cos(0.35) - z1 * np.sin(0.35)
        z2 = y0 * np.sin(0.35) + z1 * np.cos(0.35)
        p = 3.2 / (3.2 - z2)
        X, Y = c + x1 * R * p, c + y2 * R * p
        img = Image.new("RGB", (big, big), (0, 0, 0))
        d = ImageDraw.Draw(img)
        order = np.argsort(z2[edges].mean(1))
        for a, b in edges[order]:
            depth = (z2[a] + z2[b]) / 4 + 0.5
            bend = 0.3 * np.sin(seed[a] * 5 + seed[b] + th)
            mx = (X[a] + X[b]) / 2 - (Y[b] - Y[a]) * bend
            my = (Y[a] + Y[b]) / 2 + (X[b] - X[a]) * bend
            u = np.linspace(0, 1, 5)
            cx = (1 - u) ** 2 * X[a] + 2 * (1 - u) * u * mx + u ** 2 * X[b]
            cy = (1 - u) ** 2 * Y[a] + 2 * (1 - u) * u * my + u ** 2 * Y[b]
            shade = col * (0.25 + 0.6 * depth) + hot * 0.25 * depth ** 3
            d.line(list(zip(cx, cy)), fill=tuple(np.clip(shade, 0, 255).astype(int)), width=1)
        count = 40 if active else 14
        for e, off in sparks[:count]:
            a, b = edges[int(e)]
            u = (off + i / n * (3 if active else 1)) % 1
            t0 = max(0.0, u - 0.6)
            d.line(
                [
                    (X[a] + (X[b] - X[a]) * t0, Y[a] + (Y[b] - Y[a]) * t0),
                    (X[a] + (X[b] - X[a]) * u, Y[a] + (Y[b] - Y[a]) * u),
                ],
                fill=(255, 170, 140),
                width=2,
            )
            hx, hy = X[a] + (X[b] - X[a]) * u, Y[a] + (Y[b] - Y[a]) * u
            d.ellipse((hx - 2.5, hy - 2.5, hx + 2.5, hy + 2.5), fill=(255, 240, 230))
        glow = img.filter(ImageFilter.GaussianBlur(big * 0.02))
        img = ImageChops.add(ImageChops.add(img, glow), glow)
        core = Image.new("RGB", (big, big), (0, 0, 0))
        r = float(big * (0.07 + 0.015 * np.sin(2 * th) + (0.03 if active else 0)))
        ImageDraw.Draw(core).ellipse((c - r, c - r, c + r, c + r), fill=(255, 230, 215))
        img = ImageChops.add(img, core.filter(ImageFilter.GaussianBlur(r * 0.8)))
        haze = Image.new("RGB", (big, big), (0, 0, 0))
        hr = big * 0.4
        ImageDraw.Draw(haze).ellipse(
            (c - hr, c - hr, c + hr, c + hr), fill=tuple(int(v * 0.35) for v in rgb)
        )
        img = ImageChops.add(img, haze.filter(ImageFilter.GaussianBlur(big * 0.12)))
        arr = np.array(img)
        img = Image.fromarray(arr, "RGB")
        out = img.convert("RGBA")
        alpha = img.convert("L").point(lambda v: 0 if v < 8 else min(255, int(v * 1.7)))
        out.putalpha(alpha)
        small = out.resize((size, size), Image.LANCZOS)
        # Transparency, done the robust Windows way: tkinter's canvas does not
        # reliably honour the PhotoImage alpha channel, but ``-transparentcolor``
        # matches an EXACT colour. Map every near-black background pixel to the
        # key colour so the area around the orb is truly see-through (no black
        # box), while the bright web/core/haze keep their own colours.
        # NOTE: this must run AFTER the LANCZOS resize — resampling blends and
        # re-rounds pixels, which would shift exact key pixels back to (0,0,0).
        sarr = np.array(small)
        near_black = sarr[:, :, :3].max(axis=2) < 8
        sarr[near_black, 0] = KEY_RGB[0]
        sarr[near_black, 1] = KEY_RGB[1]
        sarr[near_black, 2] = KEY_RGB[2]
        frames.append(Image.fromarray(sarr, "RGBA"))
    return frames


# State -> window opacity (Ultron's widget dims while idle).
ALPHA = {
    "idle": 0.9,
    "hearing": 1.0,
    "thinking": 1.0,
    "speaking": 1.0,
    "paused": 0.55,
    "error": 0.9,
    "starting": 0.6,
}


class OrbWidget:
    """Small always-on-top orb with the AI's name under it.

    Click = open the app, drag = move, right-click = menu, Esc = hide.
    ``set_state`` is thread-safe; frames are pre-rendered in a background
    thread because rendering all looks takes a few seconds.

    Threading: tkinter's Tcl interpreter belongs to ONE apartment (thread).
    Every Tk object is therefore created — and every cross-thread call is
    marshalled — on the thread that runs ``run()`` (the orb thread).
    Calling ``tk.Tk()`` on the main thread and ``mainloop()`` on the orb
    thread raises "Calling Tcl from different apartment" and kills the orb.
    """

    KEY = "#010203"  # this colour is see-through on Windows

    def __init__(self, label: str, on_open=None, on_hide=None, size: int = 96):
        self.label = label
        self.on_open = on_open
        self.on_hide = on_hide
        # Theme-driven state colours: start from the configured orb colour so
        # the overlay follows the user's accent scheme from the first frame.
        self._colors: dict[str, tuple[int, int, int]] = dict(COLORS)
        self._click_through = False
        try:
            from walmai.config import load_config

            cfg = load_config()
            base = parse_hex_rgb(cfg.desktop.orb_color)
            if base is not None:
                self._colors = theme_colors(base)
            self._click_through = bool(cfg.desktop.orb_click_through)
        except Exception:
            pass
        try:
            import ctypes

            self.SIZE = round(size * ctypes.windll.user32.GetDpiForSystem() / 96)
        except Exception:
            self.SIZE = size
        self.state = "idle"
        self._last_esc = 0.0
        self.pil: dict[str, list] = {}
        self._press = None
        self._frame_idx = 0
        # Tk objects — created on the orb thread inside run(), never here.
        self.root = None
        self.win = None
        self.canvas = None
        self._img = None
        self._text = None
        self._shadow = None
        self._photo = None
        self._built = threading.Event()
        self._calls: queue.Queue = queue.Queue()
        threading.Thread(target=self._render_all, daemon=True, name="orb-render").start()

    # -- thread marshalling ----------------------------------------------------
    def _post(self, fn) -> None:
        """Queue a callable to run on the Tk-owning thread."""
        self._calls.put(fn)

    def _pump(self) -> None:
        """Drain queued calls; scheduled repeatedly on the Tk thread."""
        try:
            while True:
                fn = self._calls.get_nowait()
                try:
                    fn()
                except Exception:
                    pass
        except queue.Empty:
            pass
        if self.root is not None:
            self.root.after(80, self._pump)

    def _apply_label(self, label: str) -> None:
        try:
            self.canvas.itemconfig(self._text, text=label)
            self.canvas.itemconfig(self._shadow, text=label)
        except Exception:
            pass

    def _deiconify(self) -> None:
        try:
            self.win.deiconify()
        except Exception:
            pass

    def _quit_mainloop(self) -> None:
        try:
            self.root.quit()
        except Exception:
            pass

    # -- rendering ------------------------------------------------------------
    def _render_all(self) -> None:
        try:
            colors = self._colors
            for st in ("idle", "starting", "paused", "hearing", "speaking", "thinking", "error"):
                self.pil[st] = orb_frames(
                    colors[st], self.SIZE, active=st in ACTIVE
                )
        except Exception:
            pass

    def _tick(self) -> None:
        try:
            frames = self.pil.get(self.state) or self.pil.get("idle")
            if frames:
                img = frames[self._frame_idx % len(frames)]
                self._frame_idx += 1
                self._set_photo(img)
                self.win.attributes("-alpha", ALPHA.get(self.state, 0.9))
            self.canvas.after(70, self._tick)
        except Exception:
            pass

    _photo = None

    def _set_photo(self, img) -> None:
        from PIL import ImageTk

        self._photo = ImageTk.PhotoImage(img)
        self.canvas.itemconfig(self._img, image=self._photo)

    # -- interaction -----------------------------------------------------------
    def _open(self) -> None:
        if self.on_open:
            self.on_open()

    def _hide(self) -> None:
        self._save_pos()
        self.win.withdraw()
        if self.on_hide:
            self.on_hide()

    def _on_esc(self) -> None:
        """Esc hides the orb; double-Esc (within 600ms) is the kill switch:
        a running conversation session is stopped too (DeskDive's port)."""
        self._hide()
        now = time.time()
        if now - self._last_esc < 0.6:
            self._last_esc = 0.0
            try:
                from walmai import conversation

                if conversation.status().get("running"):
                    # stop() joins the loop thread - keep the Tk thread free.
                    threading.Thread(target=conversation.stop, daemon=True, name="esc-kill").start()
            except Exception:
                pass
        else:
            self._last_esc = now

    def _toggle_click_through(self) -> None:
        """DeskDive HUD exclusion: mouse clicks pass through the orb to the desktop."""
        try:
            from walmai.config import load_config, save_config

            cfg = load_config()
            cfg.desktop.orb_click_through = not cfg.desktop.orb_click_through
            save_config(cfg)
            self._apply_click_through(cfg.desktop.orb_click_through)
        except Exception:
            pass

    def _apply_click_through(self, on: bool) -> None:
        """WS_EX_TRANSPARENT on/off — the robust Windows way (tkinter alpha
        only fakes visuals; this makes the whole orb mouse-transparent)."""
        try:
            import ctypes

            hwnd = int(self.win.frame(), 16)
            user32 = ctypes.windll.user32
            GWL_EXSTYLE = -20
            WS_EX_TRANSPARENT = 0x20
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            style = (style | WS_EX_TRANSPARENT) if on else (style & ~WS_EX_TRANSPARENT)
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
            self._click_through = bool(on)
        except Exception:
            pass

    def _down(self, e) -> None:
        self._press = [e.x_root, e.y_root, self.win.winfo_x(), self.win.winfo_y(), False]

    def _drag(self, e) -> None:
        if not self._press:
            return
        x0, y0, wx, wy, moved = self._press
        dx, dy = e.x_root - x0, e.y_root - y0
        if moved or abs(dx) + abs(dy) > 4:
            self._press[4] = True
            self.win.geometry(f"+{wx + dx}+{wy + dy}")

    def _up(self, e) -> None:
        was_drag = self._press and self._press[4]
        self._press = None
        if not was_drag:
            self.win.deiconify()
            self._open()
        self._save_pos()

    def _save_pos(self) -> None:
        try:
            import json

            from walmai.config import state_dir

            p = state_dir() / "orb-pos.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(
                json.dumps([self.win.winfo_x(), self.win.winfo_y()]), encoding="utf-8"
            )
        except Exception:
            pass

    def _load_pos(self):
        try:
            import json

            from walmai.config import state_dir

            p = state_dir() / "orb-pos.json"
            if p.exists():
                pos = json.loads(p.read_text(encoding="utf-8"))
                return tuple(pos)
        except Exception:
            pass
        return None

    # -- public API ----------------------------------------------------------------
    def set_state(self, state: str) -> None:
        """Thread-safe state change (idle/hearing/thinking/speaking/paused/error)."""
        if state in self._colors:
            self.state = state
            self._frame_idx = 0

    def set_label(self, label: str) -> None:
        """Thread-safe rename of the label under the orb."""
        self.label = label
        self._post(lambda: self._apply_label(label))

    def set_theme_color(self, hexstr: str) -> None:
        """Thread-safe recolour: re-render every state in the new theme colour."""
        base = parse_hex_rgb(hexstr)
        if base is None:
            return
        self._colors = theme_colors(base)
        self._post(lambda: self._apply_theme())

    def set_click_through(self, on: bool) -> None:
        """Thread-safe click-through toggle (tray menu; DeskDive HUD exclusion)."""
        self._click_through = bool(on)
        try:
            if self.win is not None:
                self._post(lambda: self._apply_click_through(bool(on)))
        except Exception:
            pass

    def _apply_theme(self) -> None:
        try:
            self.canvas.itemconfig(
                self._text, fill="#%02x%02x%02x" % self._colors["idle"]
            )
        except Exception:
            pass
        # Full re-render off the Tk thread (takes a couple of seconds; the
        # tick loop keeps showing the old frames until each state swaps).
        threading.Thread(target=self._render_all, daemon=True, name="orb-recolour").start()

    def show(self) -> None:
        self._post(self._deiconify)

    def run(self) -> None:
        """Own this thread: build the whole Tk tree here, then run mainloop.

        tkinter's Tcl interpreter is apartment-bound — creating it on one
        thread and pumping it on another raises RuntimeError, so every widget
        is born on *this* thread.
        """
        import tkinter as tk

        self.root = tk.Tk()
        self.root.withdraw()
        self.win = tk.Toplevel(self.root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True, "-transparentcolor", self.KEY)
        self.win.configure(bg=self.KEY)
        self.LABEL_H = round(self.SIZE * 0.3)
        self.canvas = tk.Canvas(
            self.win, width=self.SIZE, height=self.SIZE + self.LABEL_H,
            bg=self.KEY, highlightthickness=0, bd=0,
        )
        self.canvas.pack()
        self._img = self.canvas.create_image(0, 0, anchor="nw")
        # The name under the orb — shadow first for legibility on any wallpaper.
        font = ("Segoe UI", max(10, round(self.SIZE * 0.16)), "bold")
        ty = self.SIZE + self.LABEL_H // 2
        self._shadow = self.canvas.create_text(
            self.SIZE // 2 + 1, ty + 1, text=self.label, fill="#1a0202", font=font
        )
        self._text = self.canvas.create_text(
            self.SIZE // 2, ty, text=self.label,
            fill="#%02x%02x%02x" % self._colors["idle"], font=font,
        )
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x, y = self._load_pos() or (sw - self.SIZE - 24, sh - self.SIZE - 90)
        try:
            import ctypes

            m = ctypes.windll.user32.GetSystemMetrics
            vx, vy, vw, vh = m(76), m(77), m(78), m(79)
            x = min(max(vx, x), vx + vw - self.SIZE)
            y = min(max(vy, y), vy + vh - self.SIZE)
        except Exception:
            pass
        self.win.geometry(f"{self.SIZE}x{self.SIZE + self.LABEL_H}+{x}+{y}")

        menu = tk.Menu(self.win, tearoff=0)
        menu.add_command(label=f"Open {self.label}", command=self._open)
        menu.add_command(
            label=f"{'✓ ' if self._click_through else ''}Click-through (clicks pass through orb)",
            command=self._toggle_click_through,
        )
        menu.add_command(label="Hide orb", command=self._hide)
        for ev, fn in (
            ("<ButtonPress-1>", self._down),
            ("<B1-Motion>", self._drag),
            ("<ButtonRelease-1>", self._up),
            ("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root)),
        ):
            self.canvas.bind(ev, fn)
        self.root.bind("<Escape>", lambda e: self._on_esc())

        # DeskDive HUD port: persisted click-through applies from the first frame.
        self._apply_click_through(self._click_through)

        self._built.set()
        self.canvas.after(60, self._tick)
        self.root.after(80, self._pump)
        self.root.mainloop()

    def stop(self) -> None:
        """Thread-safe: queue the quit onto the Tk thread."""
        self._post(self._quit_mainloop)

