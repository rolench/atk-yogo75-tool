"""Pixel conversion for the 6x6 screen — pure functions over pixel tuples.

The screen is a 6x6 grid, row-major from the top-left, so
``index = row * 6 + col``. Two encodings are used on the wire:

* **RGB888** (108 bytes) for the *persistent* image command ``0x3B``;
* **RGB565 little-endian** (72 bytes) for the *volatile* streaming command
  ``0x3C``.

Loading image files needs Pillow, imported lazily so the rest of the package
(and the tests for these pure functions) works without it.
"""

from __future__ import annotations

from collections.abc import Sequence

GRID = 6
PIXELS = GRID * GRID  # 36
RGB888_SIZE = PIXELS * 3  # 108
RGB565_SIZE = PIXELS * 2  # 72

Pixel = tuple[int, int, int]


def _clamp8(v: int) -> int:
    return 0 if v < 0 else 255 if v > 255 else int(v)


def scale_brightness(pixels: Sequence[Pixel], factor: float) -> list[Pixel]:
    """Scale every channel by ``factor`` (0..1). A real LED-current cut, linear."""
    if factor >= 1.0:
        return [(_clamp8(r), _clamp8(g), _clamp8(b)) for r, g, b in pixels]
    return [
        (_clamp8(round(r * factor)), _clamp8(round(g * factor)), _clamp8(round(b * factor)))
        for r, g, b in pixels
    ]


def to_rgb888(pixels: Sequence[Pixel]) -> bytes:
    """36 RGB pixels -> 108 bytes, row-major, R,G,B per pixel."""
    if len(pixels) != PIXELS:
        raise ValueError(f"need {PIXELS} pixels, got {len(pixels)}")
    buf = bytearray(RGB888_SIZE)
    for i, (r, g, b) in enumerate(pixels):
        buf[i * 3] = _clamp8(r)
        buf[i * 3 + 1] = _clamp8(g)
        buf[i * 3 + 2] = _clamp8(b)
    return bytes(buf)


def rgb_to_565(r: int, g: int, b: int) -> int:
    """Pack one pixel into a 16-bit RGB565 value (same maths as the firmware)."""
    return (_clamp8(r) >> 3) << 11 | (_clamp8(g) >> 2) << 5 | (_clamp8(b) >> 3)


def to_rgb565(pixels: Sequence[Pixel]) -> bytes:
    """36 RGB pixels -> 72 bytes, row-major, 16-bit RGB565 little-endian."""
    if len(pixels) != PIXELS:
        raise ValueError(f"need {PIXELS} pixels, got {len(pixels)}")
    buf = bytearray(RGB565_SIZE)
    for i, (r, g, b) in enumerate(pixels):
        v = rgb_to_565(r, g, b)
        buf[i * 2] = v & 0xFF
        buf[i * 2 + 1] = (v >> 8) & 0xFF
    return bytes(buf)


def solid(color: Pixel) -> list[Pixel]:
    """A full 6x6 frame of one colour."""
    return [color] * PIXELS


def parse_hex_color(text: str) -> Pixel:
    """'#ff0055' or 'ff0055' -> (255, 0, 85)."""
    s = text.lstrip("#").strip()
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        raise ValueError(f"invalid hex colour: {text!r}")
    try:
        return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    except ValueError as exc:
        raise ValueError(f"invalid hex colour: {text!r}") from exc


def image_to_pixels(path: str) -> list[Pixel]:
    """Load any image file and downscale it to a 6x6 list of RGB pixels."""
    from PIL import Image  # lazy: only needed for file input

    with Image.open(path) as im:
        im = im.convert("RGB").resize((GRID, GRID), Image.NEAREST)
        data = list(im.getdata())
    return [(r, g, b) for r, g, b in data]


def pixels_to_png(pixels: Sequence[Pixel], path: str, scale: int = 32) -> None:
    """Save a 6x6 pixel list as a PNG, upscaled ``scale``x with nearest-neighbour."""
    from PIL import Image  # lazy

    if len(pixels) != PIXELS:
        raise ValueError(f"need {PIXELS} pixels, got {len(pixels)}")
    im = Image.new("RGB", (GRID, GRID))
    im.putdata([(int(r), int(g), int(b)) for r, g, b in pixels])
    if scale > 1:
        im = im.resize((GRID * scale, GRID * scale), Image.NEAREST)
    im.save(path)


def gif_to_frames(path: str) -> list[list[Pixel]]:
    """Load an animated GIF into a list of 6x6 frames (one per GIF frame)."""
    from PIL import Image, ImageSequence  # lazy

    frames: list[list[Pixel]] = []
    with Image.open(path) as im:
        for frame in ImageSequence.Iterator(im):
            small = frame.convert("RGB").resize((GRID, GRID), Image.NEAREST)
            frames.append([(r, g, b) for r, g, b in small.getdata()])
    return frames
