"""Physical layout of the YOGO 75 key LEDs and host-computed light effects.

The per-key LEDs are indexed **row-major, left-to-right, top-to-bottom**,
confirmed on hardware (lighting LEDs 0-5 lit esc..f5, and the index wrapped from
``del`` to the backtick key of the next row). The 75% layout has these per-row
key counts, top to bottom:

    row 0  function row  esc f1..f12 pri ins del        16
    row 1  number row    ` 1..0 - = backspace home      15
    row 2  qwerty        tab Q..P [ ] \\ end             15
    row 3  home row      caps A..L ; ' enter pgup        14
    row 4  shift row     shift Z..M , . / shift up pgdn  14
    row 5  bottom row    ctrl opt cmd space ... arrows   10

That is 84 LEDs. Each LED gets a normalised position ``(xn, yn)`` in ``0..1`` and
an approximate board position ``(ax, ay)`` (each row stretched to a common width)
so geometric effects line up across rows of different length.

Effects are pure: ``effect(t, layout) -> list[(r, g, b)]`` of length ``NLED``,
with ``t`` the elapsed time in seconds. They carry no I/O, so they are unit
testable without a device.
"""

from __future__ import annotations

import colorsys
import math

#: Key count per physical row, top to bottom.
ROWS = (16, 15, 15, 14, 14, 10)

#: Board aspect used for (ax, ay): ~16 wide by 6 tall.
_BOARD_W = 16.0
_BOARD_H = 6.0

Layout = list[tuple[float, float, float, float]]  # (xn, yn, ax, ay) per LED


def _build() -> Layout:
    out: Layout = []
    nrows = len(ROWS)
    for r, n in enumerate(ROWS):
        for c in range(n):
            xn = c / (n - 1) if n > 1 else 0.5
            yn = r / (nrows - 1)
            out.append((xn, yn, xn * _BOARD_W, yn * _BOARD_H))
    return out


LAYOUT: Layout = _build()
NLED = len(LAYOUT)  # 84
_CENTER = (_BOARD_W / 2.0, _BOARD_H / 2.0)


def _hsv(h: float, s: float, v: float) -> tuple[int, int, int]:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return int(r * 255), int(g * 255), int(b * 255)


def plasma(t: float, layout: Layout) -> list[tuple[int, int, int]]:
    """A rainbow plasma flowing diagonally across the board."""
    out = []
    for xn, yn, ax, ay in layout:
        h = 0.55 * xn + 0.30 * yn + t * 0.25 + 0.12 * math.sin(6.283 * (xn + t * 0.5))
        out.append(_hsv(h, 1.0, 1.0))
    return out


def ripple(t: float, layout: Layout) -> list[tuple[int, int, int]]:
    """Concentric waves expanding from the centre of the board."""
    cx, cy = _CENTER
    hue = 0.6 + 0.15 * math.sin(t * 0.6)
    out = []
    for _xn, _yn, ax, ay in layout:
        d = math.hypot(ax - cx, ay - cy)
        v = 0.5 + 0.5 * math.sin(d * 1.1 - t * 6.0)
        out.append(_hsv(hue, 0.9, v * v))
    return out


def sweep(t: float, layout: Layout) -> list[tuple[int, int, int]]:
    """A bright colour bar sweeping left to right, hue drifting over time."""
    pos = (t * 0.5 % 1.0) * _BOARD_W
    out = []
    for _xn, yn, ax, _ay in layout:
        v = max(0.0, 1.0 - abs(ax - pos) / 2.5)
        out.append(_hsv(t * 0.2 + 0.1 * yn, 1.0, v * v))
    return out


def rain(t: float, layout: Layout) -> list[tuple[int, int, int]]:
    """Green drops falling down each column (Matrix-style)."""
    out = []
    for _xn, _yn, ax, ay in layout:
        col = round(ax)
        drop = (t * 5.0 + col * 0.9) % 7.0
        d = ay - (drop - 1.0)
        v = math.exp(-(d * d) * 1.5) if d >= -0.5 else 0.0
        out.append(_hsv(0.33 + 0.04 * math.sin(col), 0.85, v))
    return out


def breathe(t: float, layout: Layout) -> list[tuple[int, int, int]]:
    """The whole board breathing, with the hue slowly cycling."""
    v = 0.12 + 0.88 * (0.5 + 0.5 * math.sin(t * 1.5))
    h = (t * 0.08) % 1.0
    return [_hsv(h, 1.0, v) for _ in layout]


def spiral(t: float, layout: Layout) -> list[tuple[int, int, int]]:
    """A rotating rainbow pinwheel around the centre."""
    cx, cy = _CENTER
    out = []
    for _xn, _yn, ax, ay in layout:
        ang = math.atan2(ay - cy, ax - cx) / (2 * math.pi)
        r = math.hypot(ax - cx, ay - cy)
        out.append(_hsv(ang + r * 0.05 + t * 0.3, 1.0, 1.0))
    return out


#: Effect name -> function, in a sensible demo order.
EFFECTS = {
    "plasma": plasma,
    "ripple": ripple,
    "sweep": sweep,
    "rain": rain,
    "breathe": breathe,
    "spiral": spiral,
}
