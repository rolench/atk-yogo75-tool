"""Pixel encodings for the 6x6 screen."""

from __future__ import annotations

import pytest

from atk_yogo import codec


def test_rgb888_size_and_order() -> None:
    px = [(0, 0, 0)] * 36
    px[0] = (1, 2, 3)
    px[35] = (10, 20, 30)
    buf = codec.to_rgb888(px)
    assert len(buf) == codec.RGB888_SIZE == 108
    assert buf[0:3] == bytes((1, 2, 3))
    assert buf[-3:] == bytes((10, 20, 30))


def test_rgb565_little_endian() -> None:
    # Pure red 0xF800 -> little-endian 0x00 0xF8.
    buf = codec.to_rgb565(codec.solid((255, 0, 0)))
    assert len(buf) == codec.RGB565_SIZE == 72
    assert buf[0] == 0x00 and buf[1] == 0xF8


def test_rgb_to_565_channels() -> None:
    assert codec.rgb_to_565(255, 0, 0) == 0xF800
    assert codec.rgb_to_565(0, 255, 0) == 0x07E0
    assert codec.rgb_to_565(0, 0, 255) == 0x001F


def test_parse_hex_color() -> None:
    assert codec.parse_hex_color("#ff0055") == (255, 0, 85)
    assert codec.parse_hex_color("f05") == (255, 0, 85)
    with pytest.raises(ValueError):
        codec.parse_hex_color("nope")


def test_brightness_scaling() -> None:
    out = codec.scale_brightness([(255, 115, 0)], 0.25)
    assert out == [(64, 29, 0)]


def test_wrong_pixel_count() -> None:
    with pytest.raises(ValueError):
        codec.to_rgb888([(0, 0, 0)] * 10)
