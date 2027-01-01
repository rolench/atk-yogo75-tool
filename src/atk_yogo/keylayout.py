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

That is 84 LEDs. Key widths are in standard key units (1u = one letter key), read
off a photo of the board; every row adds up to exactly 16u. Each LED gets the
centre of its key as ``(ax, ay)`` in units on the 16x6 board, and the same point
normalised to ``0..1`` as ``(xn, yn)``.

Effects are pure: ``effect(t, layout) -> list[(r, g, b)]`` of length ``NLED``,
with ``t`` the elapsed time in seconds. They carry no I/O, so they are unit
testable without a device.
"""

from __future__ import annotations

import colorsys
import math

#: Every key as (name, width in units), in LED order, top row first.
KEY_ROWS: tuple[tuple[tuple[str, float], ...], ...] = (
    (("esc", 1), ("f1", 1), ("f2", 1), ("f3", 1), ("f4", 1), ("f5", 1), ("f6", 1),
     ("f7", 1), ("f8", 1), ("f9", 1), ("f10", 1), ("f11", 1), ("f12", 1), ("pri", 1),
     ("ins", 1), ("del", 1)),
    (("grave", 1), ("1", 1), ("2", 1), ("3", 1), ("4", 1), ("5", 1), ("6", 1), ("7", 1),
     ("8", 1), ("9", 1), ("0", 1), ("minus", 1), ("equal", 1), ("backspace", 2),
     ("home", 1)),
    (("tab", 1.5), ("q", 1), ("w", 1), ("e", 1), ("r", 1), ("t", 1), ("y", 1), ("u", 1),
     ("i", 1), ("o", 1), ("p", 1), ("lbracket", 1), ("rbracket", 1), ("backslash", 1.5),
     ("end", 1)),
    (("caps", 1.75), ("a", 1), ("s", 1), ("d", 1), ("f", 1), ("g", 1), ("h", 1), ("j", 1),
     ("k", 1), ("l", 1), ("semicolon", 1), ("quote", 1), ("enter", 2.25), ("pgup", 1)),
    (("lshift", 2.25), ("z", 1), ("x", 1), ("c", 1), ("v", 1), ("b", 1), ("n", 1), ("m", 1),
     ("comma", 1), ("period", 1), ("slash", 1), ("rshift", 1.75), ("up", 1), ("pgdn", 1)),
    (("lctrl", 1.25), ("lopt", 1.25), ("lcmd", 1.25), ("space", 6.25), ("rcmd", 1),
     ("fn", 1), ("ropt", 1), ("left", 1), ("down", 1), ("right", 1)),
)

#: Other accepted spellings -> key name.
ALIASES = {
    "`": "grave", "-": "minus", "=": "equal", "[": "lbracket", "]": "rbracket",
    "\\": "backslash", ";": "semicolon", "'": "quote", ",": "comma", ".": "period",
    "/": "slash", " ": "space", "escape": "esc", "delete": "del", "insert": "ins",
    "prtsc": "pri", "print": "pri", "return": "enter", "capslock": "caps",
    "pageup": "pgup", "pagedown": "pgdn", "shift": "lshift", "ctrl": "lctrl",
    "opt": "lopt", "alt": "lopt", "lalt": "lopt", "ralt": "ropt",
    "cmd": "lcmd", "win": "lcmd", "lwin": "lcmd", "rwin": "rcmd",
}

KEY_NAMES: tuple[str, ...] = tuple(name for row in KEY_ROWS for name, _ in row)
_INDEX = {name: i for i, name in enumerate(KEY_NAMES)}

_BOARD_W = 16.0
_BOARD_H = float(len(KEY_ROWS))

Layout = list[tuple[float, float, float, float]]  # (xn, yn, ax, ay) per LED


def _build() -> Layout:
    out: Layout = []
    for r, row in enumerate(KEY_ROWS):
        left = 0.0
        for _name, width in row:
            ax, ay = left + width / 2, r + 0.5
            out.append((ax / _BOARD_W, ay / _BOARD_H, ax, ay))
            left += width
    return out


def key_index(name: str) -> int:
    """LED index of a key name or alias (case-insensitive). ValueError if unknown."""
    key = name.lower() if name == " " else name.strip().lower()
    key = ALIASES.get(key, key)
    if key not in _INDEX:
        raise ValueError(f"unknown key {name!r}; keys are: {', '.join(KEY_NAMES)}")
    return _INDEX[key]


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
        col = int(ax)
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
