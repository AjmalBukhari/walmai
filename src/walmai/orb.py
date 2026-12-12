"""The WalmAI floating orb — an always-on-top tkinter sphere.

States drive the colour: idle (brand red), listening (green), thinking (amber),
speaking (blue). Click opens the HUD; drag moves it. Runs in its own thread
with its own Tk mainloop.
"""

from __future__ import annotations

import queue
import threading

STATE_COLORS = {
    "idle": "#e10600",
    "listening": "#00c853",
    "thinking": "#ffb300",
    "speaking": "#2979ff",
}


class Orb:
    """Floating orb window. Create, then ``run()`` (blocks that thread)."""

    def __init__(self, color: str = "#e10600", size: int = 96, on_click=None):
        self.color = color
        self.size = size
        self.on_click = on_click
        self._state = "idle"
        self._cmd: queue.Queue = queue.Queue()
        self._root = None

    # -- thread-safe API --------------------------------------------------
    def set_state(self, state: str) -> None:
        self._cmd.put(("state", state))

    def stop(self) -> None:
        self._cmd.put(("quit", None))

    # -- tkinter ----------------------------------------------------------
    def run(self) -> None:
        try:
            import tkinter as tk
        except ImportError:
            return  # headless: orb is optional
        try:
            self._run_tk(tk)
        except Exception:
            pass  # never take the app down because of the orb

    def _run_tk(self, tk) -> None:
        from PIL import Image, ImageTk

        from walmai.desktop_icon import make_orb_image

        root = tk.Tk()
        self._root = root
        root.overrideredirect(True)
        root.wm_attributes("-topmost", True)
        root.config(bg="black")
        try:
            root.wm_attributes("-transparentcolor", "black")  # Windows
        except tk.TclError:
            pass

        img = make_orb_image(self.size, STATE_COLORS.get(self._state, self.color))
        self._photo = ImageTk.PhotoImage(img)
        canvas = tk.Canvas(root, width=self.size, height=self.size,
                           bg="black", highlightthickness=0, bd=0)
        canvas.pack()
        canvas.create_image(self.size // 2, self.size // 2, image=self._photo)

        # position: bottom-right corner
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"+{sw - self.size - 40}+{sh - self.size - 120}")

        canvas.bind("<Button-1>", self._on_click)
        canvas.bind("<B1-Motion>", self._on_drag)
        root.bind("<Escape>", lambda e: self.stop())

        self._drift(root)
        root.mainloop()

    def _on_click(self, _event) -> None:
        if self.on_click:
            threading.Thread(target=self.on_click, daemon=True).start()

    def _on_drag(self, event) -> None:
        root = self._root
        if root is None:
            return
        x = root.winfo_pointerx() - event.x
        y = root.winfo_pointery() - event.y
        root.geometry(f"+{x}+{y}")

    def _drift(self, root) -> None:
        """Pulse the orb gently; apply state colour changes."""
        try:
            from PIL import Image, ImageTk

            from walmai.desktop_icon import make_orb_image

            cmd = None
            try:
                cmd = self._cmd.get_nowait()
            except queue.Empty:
                pass
            if cmd is not None:
                kind, value = cmd
                if kind == "quit":
                    root.quit()
                    return
                if kind == "state" and value in STATE_COLORS:
                    self._state = value
                    img = make_orb_image(self.size, STATE_COLORS[value])
                    self._photo = ImageTk.PhotoImage(img)
                    for item in root.winfo_children():
                        if isinstance(item, __import__("tkinter").Canvas):
                            item.delete("all")
                            item.create_image(self.size // 2, self.size // 2,
                                              image=self._photo)
            root.after(120, lambda: self._drift(root))
        except Exception:
            pass
