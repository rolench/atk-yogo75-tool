"""The ATK Yogo 75 Pro vendor HID wire protocol — pure, no I/O.

Reverse-engineered from the ATK HUB v3 web bundle and confirmed by
disassembling firmware 1.26 (see the vault notes). Everything here is pure
functions over bytes so it imports and tests without a device or hidapi.

Wire format of one 64-byte output report::

    off size field
     0   1   0xAA   magic — required on EVERY packet, even bare commands
     1   1   command id (see Cmd)
     2   2   payload offset into the destination buffer, little-endian
     4   1   chunk length byte (the firmware copies exactly this many bytes)
     5   1   sequence counter / request code, increments per packet
     6   1   reserved, 0
     7   1   status: 0x00 request; device replies 0x55 = OK, 0x0F = rejected
     8  56   payload

The device answers every command by echoing the packet with byte 7 set, so an
ACK is matched on (magic, command, status==0x55). Note: an ACK only means the
packet was accepted, not that anything is visible on screen.
"""

from __future__ import annotations

from enum import IntEnum

MAGIC = 0xAA
REPORT_SIZE = 64
HEADER_SIZE = 8
MAX_CHUNK = REPORT_SIZE - HEADER_SIZE  # 56
STATUS_OK = 0x55
STATUS_REJECTED = 0x0F

# Vendor configuration channel (USB interface 1).
VENDOR_ID = 0x373B
# Known product ids -> label. Cable/primary first, then 2.4 GHz dongle.
PRODUCT_IDS = {0x119B: "yogo_75pro", 0x11FF: "yogo_75pro_dongle"}
USAGE_PAGE = 0xFF60
USAGE = 0x61


class Cmd(IntEnum):
    """Command ids implemented by the firmware (confirmed in the jump table).

    Only the ones this tool actually uses are given friendly names; the
    destructive ones are listed so they are never sent by accident.
    """

    START = 0x10  # open AP session; lapses after ~5 s of silence
    END = 0x11  # close session
    GET_DEVICE_INFO = 0x12
    GET_FUNCTION = 0x14  # read the config/function block (backlight, screen mode…)
    SET_FUNCTION = 0x15  # write it back
    GET_CUSTOM_LED = 0x22  # read the per-key custom RGB buffer
    SET_CUSTOM_LED = 0x23  # write it (volatile render, no flash wear)
    GET_MACRO = 0x2C
    SET_MACRO = 0x2D
    GET_DEVICE_DATA = 0x2E
    POWER_INFO = 0x30  # battery
    GET_KEY_FRAMEBUFFER = 0x34  # read the live rendered per-key RGB (firmware GET, unused by app)
    SET_DOTSCREEN = 0x3B  # persistent 6x6 image (RGB888, writes flash)
    SYNC_DOT_START = 0x3C  # volatile streamed frame (RGB565-LE), no flash
    SYNC_DOT_END = 0x3D  # hand the screen back to the firmware
    GET_DOTSCREEN = 0x3A  # read back the persistent 6x6 image (firmware GET, unused by app)
    GET_RECEIVER_STATUS = 0xD0

    # --- never sent by this tool (here only to be explicit) ---
    FACTORY_RESET = 0x31


#: Commands this tool refuses to build, because a wrong packet can brick the
#: keyboard or wipe it: factory reset, key-matrix writes and the bootloader.
FORBIDDEN = frozenset({0x31}) | frozenset(range(0xA0, 0xC4))


class ProtocolError(Exception):
    """A malformed packet or an unexpected device reply."""


def build_packet(cmd: int, *, offset: int = 0, payload: bytes = b"", seq: int = 0,
                 length: int | None = None) -> bytes:
    """Assemble one 64-byte report.

    ``length`` is the chunk-length byte; it defaults to ``len(payload)``. The
    firmware copies exactly ``length`` bytes from the payload into its buffer at
    ``offset``, so callers that must reproduce a captured packet byte-for-byte
    can override it. Refuses the forbidden opcodes outright.
    """
    if cmd in FORBIDDEN:
        raise ProtocolError(f"refusing to build forbidden command 0x{cmd:02x}")
    if length is None:
        length = len(payload)
    if not 0 <= length <= MAX_CHUNK:
        raise ProtocolError(f"chunk length {length} out of range 0..{MAX_CHUNK}")
    if len(payload) > MAX_CHUNK:
        raise ProtocolError(f"payload {len(payload)} bytes exceeds {MAX_CHUNK}")
    if not 0 <= offset <= 0xFFFF:
        raise ProtocolError(f"offset {offset} out of range 0..65535")
    header = bytes((
        MAGIC,
        cmd & 0xFF,
        offset & 0xFF,
        (offset >> 8) & 0xFF,
        length & 0xFF,
        seq & 0xFF,
        0x00,
        0x00,
    ))
    body = payload.ljust(MAX_CHUNK, b"\x00")
    return header + body


def is_ack(reply: bytes, cmd: int) -> bool:
    """True if ``reply`` is the device's OK echo for ``cmd``."""
    return (
        len(reply) >= HEADER_SIZE
        and reply[0] == MAGIC
        and reply[1] == (cmd & 0xFF)
        and reply[7] == STATUS_OK
    )


def reply_payload(reply: bytes) -> bytes:
    """The data portion (bytes 8..) of a device reply."""
    return bytes(reply[HEADER_SIZE:])


def chunk_offsets(total: int, step: int = MAX_CHUNK):
    """Yield (offset, size) pairs tiling ``total`` bytes in ``step``-sized chunks."""
    off = 0
    while off < total:
        yield off, min(step, total - off)
        off += step
