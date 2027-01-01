"""The packet builder must reproduce the real capture byte-for-byte."""

from __future__ import annotations

from pathlib import Path

import pytest

from atk_yogo import codec, protocol
from atk_yogo.protocol import Cmd, ProtocolError

FIXTURE = Path(__file__).resolve().parents[1] / "scripts" / "fixtures" / "red_plus_capture.txt"

# The red plus-shape drawn in ATK HUB's editor: red (245,34,45) at these cells.
RED = (245, 34, 45)
BLACK = (0, 0, 0)
RED_CELLS = [(1, 1), (1, 2), (2, 0), (3, 1), (4, 1), (4, 2), (4, 3)]


def _red_plus_pixels() -> list[tuple[int, int, int]]:
    grid = [BLACK] * 36
    for row, col in RED_CELLS:
        grid[row * 6 + col] = RED
    return grid


def test_build_packet_matches_capture() -> None:
    captured = [
        bytes.fromhex(line.strip())
        for line in FIXTURE.read_text().splitlines()
        if line.strip()
    ]
    buf = codec.to_rgb888(_red_plus_pixels())
    # The capture used sequence counters 0x78 and 0x79, chunk length byte 0x38.
    chunk0 = protocol.build_packet(Cmd.SET_DOTSCREEN, offset=0, payload=buf[0:56],
                                   seq=0x78, length=0x38)
    chunk1 = protocol.build_packet(Cmd.SET_DOTSCREEN, offset=56, payload=buf[56:108],
                                   seq=0x79, length=0x38)
    assert chunk0 == captured[0]
    assert chunk1 == captured[1]


def test_packet_is_64_bytes() -> None:
    assert len(protocol.build_packet(Cmd.START)) == protocol.REPORT_SIZE


def test_forbidden_commands_refused() -> None:
    with pytest.raises(ProtocolError):
        protocol.build_packet(0x31)  # factory reset
    with pytest.raises(ProtocolError):
        protocol.build_packet(0xA1)  # bootloader flash write


def test_ack_matching() -> None:
    reply = bytes([protocol.MAGIC, 0x3B, 0, 0, 0, 1, 0, protocol.STATUS_OK]) + b"\x00" * 56
    assert protocol.is_ack(reply, 0x3B)
    assert not protocol.is_ack(reply, 0x10)
    rejected = bytearray(reply)
    rejected[7] = protocol.STATUS_REJECTED
    assert not protocol.is_ack(bytes(rejected), 0x3B)


def test_chunk_offsets() -> None:
    assert list(protocol.chunk_offsets(108)) == [(0, 56), (56, 52)]
    assert list(protocol.chunk_offsets(64)) == [(0, 56), (56, 8)]
