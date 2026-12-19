"""Tray/orb icon rendering for the WalmAI desktop shell."""

from __future__ import annotations

from pathlib import Path


def _hex_to_rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _find_logo() -> Path | None:
    here = Path(__file__).resolve()
    candidates = [
        here.parents[2] / "walmai.png",  # repo root
        here.parents[1] / "walmai.png",
        Path.cwd() / "walmai.png",
    ]
    # frozen bundle
    try:
        import sys
        if getattr(sys, "frozen", False):
            base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
            candidates.insert(0, base / "walmai.png")
            candidates.insert(1, base / "frontend" / "dist" / "walmai.png")
    except Exception:
        pass
    for c in candidates:
        try:
            if c.is_file():
                return c
        except Exception:
            pass
    return None


def make_tray_icon(size: int = 64, color: str = "#e10600", letter: str = "W"):
    """Render the tray icon. Uses walmai.png logo when available."""
    from PIL import Image, ImageDraw, ImageFont

    logo = _find_logo()
    if logo is not None:
        try:
            img = Image.open(logo).convert("RGBA")
            img = img.resize((size, size), Image.LANCZOS)
            return img
        except Exception:
            pass

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r, g, b = _hex_to_rgb(color)
    pad = size // 8
    # outer glow rings
    for i in range(pad, 0, -1):
        alpha = int(60 * (1 - i / (pad + 1)))
        d.ellipse([i, i, size - i, size - i], outline=(r, g, b, alpha), width=2)
    # sphere
    d.ellipse([pad, pad, size - pad, size - pad], fill=(r, g, b, 255))
    # specular highlight
    hl = size // 5
    d.ellipse([hl, hl, hl + size // 4, hl + size // 4], fill=(255, 255, 255, 90))
    # AI initial
    try:
        font = ImageFont.truetype("arial.ttf", size // 2)
    except OSError:
        font = ImageFont.load_default()
    text = (letter or "W")[:1].upper()
    bbox = d.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    d.text(((size - tw) / 2 - bbox[0], (size - th) / 2 - bbox[1]), text,
           fill=(255, 255, 255, 235), font=font)
    return img


def make_orb_image(size: int = 120, color: str = "#e10600"):
    """A soft radial orb used by the tkinter floating window."""
    from PIL import Image, ImageDraw, ImageFilter

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r, g, b = _hex_to_rgb(color)
    m = size // 10
    d.ellipse([m, m, size - m, size - m], fill=(r, g, b, 235))
    # inner glow
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    inset = size // 4
    gd.ellipse([inset, inset, size - inset, size - inset], fill=(255, 255, 255, 110))
    glow = glow.filter(ImageFilter.GaussianBlur(size // 12))
    img = Image.alpha_composite(img, glow)
    return img
