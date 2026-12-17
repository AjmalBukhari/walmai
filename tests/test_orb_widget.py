"""The overlay orb's frames must be truly see-through, not a black box.

The mini overlay shows the orb over the user's real desktop. Windows tkinter
only removes EXACT key-colour pixels, so the renderer composites every faint
background pixel toward the key colour through a smooth ramp. These tests
lock that contract in: corners exactly key, no wide dark haze, seamless loop.
"""

import numpy as np
import pytest

from walmai.orb_widget import ACTIVE, KEY_RGB, COLORS, orb_frames, theme_colors


def _frames(rgb, n=12, active=False):
    return orb_frames(rgb, size=64, n=n, active=active)


def test_frames_render_for_every_state():
    colors = theme_colors((0, 217, 255))
    for state in ("idle", "hearing", "thinking", "speaking", "paused", "error", "starting"):
        frames = _frames(colors[state], n=6, active=state in ACTIVE)
        assert len(frames) == 6
        assert frames[0].size == (64, 64)


def test_corners_are_exactly_the_key_colour():
    """The four corners are pure background — they must be the exact key
    colour, or the window shows black corners instead of the desktop."""
    for rgb in (COLORS["idle"], (0, 217, 255), (255, 60, 60)):
        a = np.array(_frames(rgb, n=4)[0])
        for x, y in ((0, 0), (63, 0), (0, 63), (63, 63)):
            assert tuple(int(v) for v in a[y, x, :3]) == KEY_RGB


def test_no_wide_dark_haze():
    """The old renderer left ~40% of the frame as near-black non-key pixels
    (a black rectangle behind the orb). The ramp must dissolve the faint
    background instead: what may remain just above the key colour is ONLY
    the core's own glow falloff — a thin ring hugging the centre, never a
    filled disc or a frame-wide box."""
    a = np.array(_frames(COLORS["idle"], n=4)[0])
    rgbp = a[:, :, :3].astype(int)
    key = (rgbp == np.array(KEY_RGB)).all(axis=2)
    lum = rgbp.max(axis=2)
    # "Haze" = pixels dim enough to look black on a light desktop but NOT the
    # exact key colour (so -transparentcolor cannot remove them).
    haze = (~key) & (lum >= 4) & (lum < 30)
    frac = haze.sum() / lum.size
    assert frac < 0.10, f"dark haze covers {100 * frac:.1f}% of the frame"
    # The remaining haze must hug the core (glow falloff), not fill the frame:
    # its median distance from centre stays well inside the orb's rim.
    ys, xs = np.nonzero(haze)
    radius = np.sqrt((xs - 31.5) ** 2 + (ys - 31.5) ** 2)
    assert np.median(radius) < 0.85 * 32, "haze spreads beyond the orb's glow ring"
    # And the orb must actually exist: a healthy share of bright pixels.
    assert (lum >= 60).sum() / lum.size > 0.02


def test_loop_is_seamless():
    """The wrap step (last frame -> first) must not jump harder than a
    typical consecutive step, or the orb visibly stutters every loop."""
    frames = _frames((0, 217, 255), n=24)
    arrs = [np.array(f).astype(int) for f in frames]
    steps = [np.abs(arrs[i] - arrs[i + 1]).mean() for i in range(len(arrs) - 1)]
    wrap = np.abs(arrs[0] - arrs[-1]).mean()
    median = sorted(steps)[len(steps) // 2]
    assert wrap <= 2.5 * median + 1.0, f"wrap delta {wrap:.2f} vs typical {median:.2f}"
