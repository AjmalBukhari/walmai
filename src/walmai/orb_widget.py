"""The WalmAI overlay circle — the "reactor core" orb, v0.14.1 redesign.

A layered vector-style orb, pre-rendered as a seamless loop: a gauge tick
ring, a dashed orbit, twin tilted ellipse orbits, a scanning iris arc, two
counter-rotating satellites, twinkling sparks and a white-hot breathing
core — the same design language as the frontend's SVG orb (AIOrb.tsx), so
the floating mini overlay and the app always show ONE orb.

States drive the colour and intensity:
  idle      — dim, slow turn
  hearing   — brighter, faster scan, double orbit speed
  thinking  — amber, fastest churn
  speaking  — bright
  paused/error/starting — muted

Transparency: frames are composited over the window key colour through a
smooth luminance ramp, so faint background pixels dissolve INTO the key
colour — no black box, no hard edge around the orb (the old near-black
threshold left mid-dark haze pixels visible as a black rectangle).

Home is the TOP CENTRE of the screen (v0.16.0), and the orb is DRAGGABLE
(v0.17.3): drag it anywhere and the position is remembered
(``orb-pos.json``); a plain click still opens the app. On every show the
position is clamped to the virtual screen, so a resolution change can
never strand the orb off-screen.
Click = open the app. Right-click = menu. Esc = hide.
"""

from __future__ import annotations

import queue
import threading
import time

import numpy as np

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


def top_center_pos(size: int, vx: int, vy: int, vw: int, margin: int = 14) -> tuple[int, int]:
    """Top-centre position for an overlay *size* px wide inside the virtual
    screen rect ``(vx, vy, vw, ...)`` — the orb's fixed home (v0.16.0).

    Pure arithmetic (testable without a display): horizontally centred on the
    virtual desktop, *margin* px below its top edge. A rect narrower than the
    orb clamps to the origin so the orb can never leave the screen.
    """
    x = vx + max(0, (vw - size) // 2)
    y = vy + margin
    return x, y


# Drag-vs-click separation: pointer motion (px, summed over both axes) that
# still counts as a click. Beyond it the gesture is a drag (move the orb).
DRAG_THRESHOLD_PX = 4


def exceeded_drag_threshold(dx: int, dy: int, threshold: int = DRAG_THRESHOLD_PX) -> bool:
    """True once pointer motion ``dx``/``dy`` exceeds the click/drag split.

    Pure arithmetic (testable without a display): the same 4 px rule the
    classic draggable widget used, so a click never accidentally nudges
    the orb and a deliberate drag always wins.
    """
    return abs(dx) + abs(dy) > threshold


def clamp_pos(
    x: int, y: int, w: int, h: int, vx: int, vy: int, vw: int, vh: int, margin: int = 8
) -> tuple[int, int]:
    """Keep a ``w``x``h`` window at ``(x, y)`` fully inside the virtual
    screen rect ``(vx, vy, vw, vh)``, with ``margin`` px of breathing room.

    A window bigger than the screen on an axis pins to that axis's leading
    edge, so the orb can never be dragged — or left — off-screen. Pure
    arithmetic (testable without a display).
    """
    lo_x, hi_x = vx + margin, vx + vw - w - margin
    lo_y, hi_y = vy + margin, vy + vh - h - margin
    if hi_x < lo_x:
        hi_x = lo_x
    if hi_y < lo_y:
        hi_y = lo_y
    return min(max(x, lo_x), hi_x), min(max(y, lo_y), hi_y)


ORB_POS_FILE = "orb-pos.json"


def _orb_pos_path():
    from walmai.config import state_dir

    return state_dir() / ORB_POS_FILE


def load_orb_pos() -> tuple[int, int] | None:
    """The user's dragged orb position ``(x, y)``, or None for the default
    top-centre home. A missing or corrupt file is None — never raises."""
    try:
        import json

        p = _orb_pos_path()
        if p.exists():
            pos = json.loads(p.read_text(encoding="utf-8"))
            return int(pos[0]), int(pos[1])
    except Exception:
        pass
    return None


def save_orb_pos(x: int, y: int) -> None:
    """Remember the orb's dragged position (best effort, never raises)."""
    try:
        import json

        p = _orb_pos_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps([int(x), int(y)]), encoding="utf-8")
    except Exception:
        pass


def delete_orb_pos() -> None:
    """Forget the saved position so the orb returns to its top-centre home."""
    try:
        p = _orb_pos_path()
        if p.exists():
            p.unlink()
    except Exception:
        pass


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


def orb_frames(rgb, size: int = 96, n: int = 48, active: bool = False):
    """The orb as *n* seamlessly looping frames (one full loop over n).

    Every time-varying term completes an INTEGER number of its pattern's
    periods per loop (tick ring: 60°, a multiple of its 60° major-tick
    period; dashed ring: -30°, a multiple of its 10° dash period; iris arc
    and satellites: whole revolutions; sparks/core: whole sine cycles), so
    the last frame wraps into the first with no visible jump.
    """
    from PIL import Image, ImageChops, ImageDraw, ImageFilter

    big = size * 3
    c = big / 2
    u = big / 200.0  # the SVG design is a 200x200 viewBox — same units here
    col = np.array(rgb, np.float32)

    def shade(v: float) -> tuple[int, int, int]:
        return tuple(int(x) for x in np.clip(col * v, 0, 255))

    # Stable spark positions: golden-angle shell (same formula as AIOrb.tsx).
    sparks = [
        (
            c + np.cos(i * 2.399963 - np.pi / 2) * (58 + (i % 3) * 7) * u,
            c + np.sin(i * 2.399963 - np.pi / 2) * (58 + (i % 3) * 7) * u,
            (1 + (i % 3) * 0.45) * u,
            i,
        )
        for i in range(8)
    ]

    frames = []
    for i in range(n):
        th = 2 * np.pi * i / n
        img = Image.new("RGB", (big, big), (0, 0, 0))

        d = ImageDraw.Draw(img)

        # -- Gauge tick ring: 72 ticks, major every 6th.
        tick_off = th / 6  # 60° per loop == exactly one major-tick period
        for k in range(72):
            a = k / 72 * 2 * np.pi - np.pi / 2 + tick_off
            major = k % 6 == 0
            r1 = (79 if major else 83.5) * u
            r2 = (89.5 if major else 87.5) * u
            d.line(
                [
                    (c + np.cos(a) * r1, c + np.sin(a) * r1),
                    (c + np.cos(a) * r2, c + np.sin(a) * r2),
                ],
                fill=shade(0.75) if major else shade(0.38),
                width=max(1, round((1.6 if major else 1.0) * u * 0.7)),
            )

        # -- Dashed orbit ring: 36 dashes, counter-rotating.
        dash_off = -th / 12  # -30° per loop == three dash periods
        step = 2 * np.pi / 36
        r_dash = 74 * u
        for k in range(36):
            a0 = np.degrees(k * step + dash_off)
            d.arc(
                [c - r_dash, c - r_dash, c + r_dash, c + r_dash],
                a0,
                a0 + np.degrees(step * 0.42),
                fill=shade(0.55),
                width=max(1, round(u)),
            )

        # -- Twin tilted ellipse orbits (static atom silhouette).
        for tilt, v in ((-22, 0.32), (22, 0.26)):
            layer = Image.new("RGB", (big, big), (0, 0, 0))
            rx, ry = 62 * u, 21 * u
            ImageDraw.Draw(layer).ellipse(
                (c - rx, c - ry, c + rx, c + ry),
                outline=shade(v),
                width=max(1, round(u * 0.7)),
            )
            img = ImageChops.add(img, layer.rotate(tilt, resample=Image.BICUBIC))
            d = ImageDraw.Draw(img)

        # -- Scanning iris arc: one revolution per loop, two when active.
        rev = 2 if active else 1
        ir = 47 * u
        a0 = np.degrees(rev * th) - 90
        d.arc(
            [c - ir, c - ir, c + ir, c + ir],
            a0,
            a0 + 89,
            fill=shade(0.95),
            width=max(2, round(2.0 * u)),
        )

        # -- Breathing core: concentric discs form a radial gradient (bright
        # white-hot centre, fast falloff), softly blurred so the steps melt
        # into one glow. A flat dark disc would read as a black ball behind
        # the orb — the falloff here is what makes it read as light.
        breathe = 1 + (0.05 if active else 0.03) * np.sin(2 * th)
        core = Image.new("RGB", (big, big), (0, 0, 0))
        dc = ImageDraw.Draw(core)
        for rr, v in ((30, 0.10), (24, 0.22), (18, 0.42), (13, 0.68), (9, 0.92)):
            r = rr * u * breathe
            dc.ellipse((c - r, c - r, c + r, c + r), fill=shade(v))
        r = 6 * u * breathe
        dc.ellipse((c - r, c - r, c + r, c + r), fill=(255, 244, 236))
        r = 3 * u * breathe
        dc.ellipse((c - r, c - r, c + r, c + r), fill=(255, 255, 255))
        img = ImageChops.add(img, core.filter(ImageFilter.GaussianBlur(float(3 * u))))
        d = ImageDraw.Draw(img)

        # -- Satellites on circular orbits, counter-rotating.
        r_sat = 84 * u
        for ang, rr, v in (
            (rev * th + 0.6, 2.6 * u, 0.9),
            (-rev * th + 0.6 + np.pi * 0.8, 2.0 * u, 0.7),
        ):
            x = c + np.cos(ang - np.pi / 2) * r_sat
            y = c + np.sin(ang - np.pi / 2) * r_sat
            d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=shade(v))

        # -- Twinkling sparks: whole sine cycles per loop.
        for x, y, sr, k in sparks:
            tw = 0.12 + 0.78 * (0.5 + 0.5 * np.sin(k * 1.7 + (2 + k % 3) * th))
            w = int(np.clip(255 * tw, 0, 255))
            d.ellipse((x - sr, y - sr, x + sr, y + sr), fill=(w, w, w))

        # -- Downscale, then composite over the window key colour through a
        # smooth luminance ramp: faint background pixels dissolve INTO the
        # key colour (which -transparentcolor removes exactly), bright orb
        # pixels keep their colour. No black box, no hard edge.
        small = img.resize((size, size), Image.LANCZOS)
        sarr = np.array(small, np.float32)
        lum = sarr.max(axis=2)
        # Below lo -> EXACTLY the key colour (truly see-through); above hi ->
        # untouched; between -> smoothstep ramp so the glow edge dissolves
        # instead of ending in a hard (black) boundary.
        lo, hi = 10.0, 36.0
        alpha = np.clip((lum - lo) / (hi - lo), 0.0, 1.0)
        alpha = alpha * alpha * (3.0 - 2.0 * alpha)  # smoothstep
        key = np.array(KEY_RGB, np.float32)
        out = key[None, None, :] * (1.0 - alpha[..., None]) + sarr * alpha[..., None]
        out = np.dstack(
            [
                np.clip(np.rint(out), 0, 255).astype(np.uint8),
                np.full((size, size), 255, np.uint8),
            ]
        )
        frames.append(Image.fromarray(out, "RGBA"))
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

    Home is the top centre of the screen; drag it anywhere and the position
    is remembered. Click = open the app, right-click = menu (incl. reset
    position), Esc = hide.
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
        # Drag state: [press_x, press_y, win_x, win_y, moved]; None = idle.
        self._press: list | None = None
        # Exact target of the in-flight drag (saved on release, see _drag).
        self._drag_to: tuple[int, int] | None = None
        # The user's dragged home (None => the default top-centre spot).
        self._saved_pos = load_orb_pos()
        self.pil: dict[str, list] = {}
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
            self._place_orb()
        except Exception:
            pass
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
        """Record the press: pointer position, window origin, moved flag."""
        self._press = [e.x_root, e.y_root, self.win.winfo_x(), self.win.winfo_y(), False]
        self._drag_to = None

    def _drag(self, e) -> None:
        """Move the orb with the pointer once the gesture passes the click
        threshold — a plain click never nudges it."""
        if not self._press:
            return
        x0, y0, wx, wy, moved = self._press
        dx, dy = e.x_root - x0, e.y_root - y0
        if moved or exceeded_drag_threshold(dx, dy):
            self._press[4] = True
            # Remember the exact target: the WM applies the move on its own
            # schedule, so _up saves THIS (deterministic) instead of racing
            # winfo_x()/winfo_y() against the window manager.
            self._drag_to = (wx + dx, wy + dy)
            self.win.geometry(f"+{self._drag_to[0]}+{self._drag_to[1]}")

    def _up(self, _e) -> None:
        """Release: a drag remembers the new home, a click opens the app."""
        was_drag = self._press is not None and self._press[4]
        self._press = None
        if was_drag and self._drag_to is not None:
            save_orb_pos(*self._drag_to)
            self._saved_pos = self._drag_to
        elif not was_drag:
            self.win.deiconify()
            self._open()
        self._drag_to = None

    def _reset_position(self) -> None:
        """Forget the dragged position; the orb returns to its top-centre home."""
        delete_orb_pos()
        self._saved_pos = None
        self._place_orb()

    def _place_orb(self) -> None:
        """(Re)place the orb: the dragged position if the user has one,
        otherwise the top-centre home.

        Clamped to the virtual screen on every show, so a resolution change
        (monitor plug/unplug, sleep/wake, DPI shift) can never strand the
        orb off-screen — it snaps back INTO view at its remembered spot.
        """
        vx, vy, vw, vh = 0, 0, self.SIZE + 24, self.SIZE + 24
        try:
            import ctypes

            m = ctypes.windll.user32.GetSystemMetrics
            vx, vy, vw, vh = m(76), m(77), m(78), m(79)
        except Exception:
            try:
                vw = self.root.winfo_screenwidth()
                vh = self.root.winfo_screenheight()
            except Exception:
                pass
        h = self.SIZE + self.LABEL_H
        if self._saved_pos is not None:
            x, y = clamp_pos(
                self._saved_pos[0], self._saved_pos[1], self.SIZE, h, vx, vy, vw, vh
            )
        else:
            x, y = top_center_pos(self.SIZE, vx, vy, vw)
        try:
            self.win.geometry(f"{self.SIZE}x{h}+{x}+{y}")
        except Exception:
            pass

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
        self._place_orb()

        menu = tk.Menu(self.win, tearoff=0)
        menu.add_command(label=f"Open {self.label}", command=self._open)
        menu.add_command(
            label="Reset position (top centre)", command=self._reset_position
        )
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

