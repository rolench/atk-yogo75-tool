"""High-level control of the ATK Yogo 75 Pro over the vendor channel.

This layer owns a session and exposes the operations the CLI needs: read
device info and battery, back up the writable areas, drive the 6x6 screen
(persistent image and volatile animation), read and change the backlight, and
read the macro area. Every write is ACK-checked and stops at the first anomaly,
rather than carrying on blind.

Offsets for the backlight fields come from the ATK HUB bundle (``fieldMap``);
until they are confirmed against a real backup dump on hardware, treat
``set_backlight`` as provisional — it always reads the current block first and
only changes named bytes, so it cannot scribble unknown fields.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Self

from atk_yogo import codec, protocol
from atk_yogo.protocol import Cmd, ProtocolError
from atk_yogo.transport import HidrawTransport

SESSION_TTL = 4.0  # firmware drops the session after ~5 s; refresh before that

# Byte offsets inside the 64-byte function/config block (from the bundle).
FIELD = {
    "profile": 0, "ledOnOff": 1, "ledMode": 2, "ledBrightness": 3, "ledSpeed": 4,
    "colorful": 5, "colorIndex": 6, "colorR": 7, "colorG": 8, "colorB": 9,
    "customColorIndex": 10,
    "LedTFTOnOff": 29, "LedTFTMode": 30, "LedTFTBrightness": 31, "LedTFTSpeed": 32,
    "LedTFTColorful": 33, "LedTFTColorIndex": 34,
    "LedTFTColorR": 35, "LedTFTColorG": 36, "LedTFTColorB": 37,
}
FUNCTION_BLOCK_SIZE = 64
SCREEN_MODE_CUSTOM = 6
BACKLIGHT_MODE_CUSTOM = 253  # per-key custom lighting driven from our own buffer
CUSTOM_LED_SIZE = 384  # the per-key RGB buffer: 128 LEDs x 3
DEFAULT_KEY_BRIGHTNESS = 80
KEY_LED_COUNT = 84  # physical keys with an LED on the YOGO 75


@dataclass
class DeviceInfo:
    vid: int
    pid: int
    version: str
    protocol_version: int
    profile: int
    matrix_size: int
    macro_size: int
    has_key_light: bool
    key_light_modes: int
    key_light_max_brightness: int
    key_light_max_speed: int
    has_dot_screen: bool
    dot_screen_modes: int
    dot_screen_rows: int
    dot_screen_cols: int
    dot_screen_max_brightness: int
    has_lcd: bool


def _parse_info(p: bytes) -> DeviceInfo:
    if len(p) < 39 or p[0] != 0xAA or p[1] != 0xBB:
        raise ProtocolError("device info reply missing the AA BB header")
    return DeviceInfo(
        vid=p[3] << 8 | p[2],
        pid=p[5] << 8 | p[4],
        version=f"{p[7]:02x}{p[6]:02x}",
        protocol_version=p[8],
        profile=p[9],
        matrix_size=p[12],
        macro_size=p[13],
        has_key_light=p[14] == 1,
        key_light_modes=p[15],
        key_light_max_brightness=p[16],
        key_light_max_speed=p[17],
        has_dot_screen=p[31] == 1,
        dot_screen_modes=p[32],
        dot_screen_rows=p[33],
        dot_screen_cols=p[34],
        dot_screen_max_brightness=p[35],
        has_lcd=p[38] == 1,
    )


class AtkYogo:
    """A live handle to the keyboard's vendor channel."""

    def __init__(self, transport: HidrawTransport):
        self._t = transport
        self._seq = 0
        self._session_until = 0.0
        self._info: DeviceInfo | None = None

    def __enter__(self) -> Self:
        self._t.open()
        return self

    def __exit__(self, *exc: object) -> None:
        self._t.close()

    # --- framing -----------------------------------------------------------
    def _next_seq(self) -> int:
        self._seq = (self._seq + 1) & 0xFF
        return self._seq

    def _command(self, cmd: int, *, offset: int = 0, payload: bytes = b"",
                 length: int | None = None, attempts: int = 5) -> bytes:
        pkt = protocol.build_packet(cmd, offset=offset, payload=payload,
                                    seq=self._next_seq(), length=length)
        self._t.write(pkt)
        for _ in range(attempts):
            reply = self._t.read()
            if reply is None:
                break
            if reply[0] == protocol.MAGIC and reply[1] == (cmd & 0xFF):
                if reply[7] == protocol.STATUS_OK:
                    return protocol.reply_payload(reply)
                if reply[7] == protocol.STATUS_REJECTED:
                    raise ProtocolError(f"command 0x{cmd:02x} rejected by device")
        raise ProtocolError(
            f"no ACK for command 0x{cmd:02x} (offset {offset}); stopping rather "
            f"than continuing blind"
        )

    # --- session -----------------------------------------------------------
    def start_session(self) -> None:
        now = time.monotonic()
        if now < self._session_until:
            return
        self._command(Cmd.START)
        self._session_until = now + SESSION_TTL

    # --- info / battery ----------------------------------------------------
    def info(self, refresh: bool = False) -> DeviceInfo:
        if self._info is not None and not refresh:
            return self._info
        self.start_session()
        payload = self._command(Cmd.GET_DEVICE_INFO, offset=0, length=protocol.MAX_CHUNK)
        self._info = _parse_info(payload)
        return self._info

    def battery(self) -> dict[str, object]:
        self.start_session()
        p = self._command(Cmd.POWER_INFO)
        pct = min(p[0], 100)
        return {"percent": pct, "charging": p[1] == 2}

    # --- function/config block --------------------------------------------
    def read_function_block(self) -> bytearray:
        """Read the whole 64-byte config block (backlight, screen mode, …)."""
        self.start_session()
        block = bytearray(FUNCTION_BLOCK_SIZE)
        for off, size in protocol.chunk_offsets(FUNCTION_BLOCK_SIZE):
            data = self._command(Cmd.GET_FUNCTION, offset=off, length=size)
            block[off:off + size] = data[:size]
        return block

    def write_function_block(self, block: bytes) -> None:
        """Write a full 64-byte config block back, chunked. ACK-checked.

        Callers should read-modify-write: never synthesise a block from scratch.
        """
        if len(block) != FUNCTION_BLOCK_SIZE:
            raise ValueError(f"function block must be {FUNCTION_BLOCK_SIZE} bytes")
        self.start_session()
        for off, size in protocol.chunk_offsets(FUNCTION_BLOCK_SIZE):
            self._command(Cmd.SET_FUNCTION, offset=off, payload=block[off:off + size],
                          length=size)
        # The firmware applies the staged block (and refreshes the buffer that
        # GET reads) asynchronously, and only around a new session. Re-open the
        # session and let the apply settle, so a read-after-write is accurate.
        self._session_until = 0.0
        self.start_session()
        time.sleep(0.15)
        self._session_until = 0.0

    # --- backlight ---------------------------------------------------------
    def get_backlight(self) -> dict[str, object]:
        b = self.read_function_block()
        info = self.info()
        max_speed = info.key_light_max_speed or 6
        return {
            "on": b[FIELD["ledOnOff"]] == 0,  # firmware stores 0 = on, when a mode is set
            "mode": b[FIELD["ledMode"]],
            "brightness": b[FIELD["ledBrightness"]],
            "speed": abs(b[FIELD["ledSpeed"]] - max_speed),
            "colorful": b[FIELD["colorful"]],
            "color": [b[FIELD["colorR"]], b[FIELD["colorG"]], b[FIELD["colorB"]]],
        }

    def set_backlight(self, *, mode: int | None = None, brightness: int | None = None,
                      speed: int | None = None, color: tuple[int, int, int] | None = None,
                      colorful: int | None = None) -> None:
        """Change only the named backlight fields (read-modify-write)."""
        info = self.info()
        max_speed = info.key_light_max_speed or 6
        b = self.read_function_block()
        if mode is not None:
            b[FIELD["ledMode"]] = mode & 0xFF
            b[FIELD["ledOnOff"]] = 0  # the app sets this to 0 whenever it sets a mode
        if brightness is not None:
            b[FIELD["ledBrightness"]] = max(0, min(255, brightness))
        if speed is not None:
            b[FIELD["ledSpeed"]] = abs(max_speed - max(0, min(max_speed, speed)))
        if colorful is not None:
            b[FIELD["colorful"]] = 1 if colorful else 0
        if color is not None:
            b[FIELD["colorR"]], b[FIELD["colorG"]], b[FIELD["colorB"]] = (
                c & 0xFF for c in color
            )
        self.write_function_block(bytes(b))

    # --- per-key lighting --------------------------------------------------
    def set_key_colors(self, pixels: object, *, set_mode: bool = False,
                       brightness: int | None = None) -> None:
        """Write per-key RGB colours into the custom buffer (cmd 0x23).

        ``pixels`` is an iterable of (r, g, b); up to 128 LEDs (extra ignored).
        This path writes a volatile render buffer, **not** flash, so it is safe
        to call at animation frame rates. With ``set_mode`` the backlight is
        first put in Custom (253) — needed for the buffer to be shown — at
        ``brightness`` (a level > 0, else nothing is visible).
        """
        buf = bytearray(CUSTOM_LED_SIZE)
        for i, (r, g, b) in enumerate(pixels):
            base = i * 3
            if base + 3 > CUSTOM_LED_SIZE:
                break
            buf[base], buf[base + 1], buf[base + 2] = r & 0xFF, g & 0xFF, b & 0xFF
        if set_mode:
            self.set_backlight(mode=BACKLIGHT_MODE_CUSTOM, brightness=brightness)
        self.start_session()
        # Write the whole buffer: the firmware only applies the frame once the
        # write reaches the end of the 384-byte buffer.
        for off in range(0, CUSTOM_LED_SIZE, protocol.MAX_CHUNK):
            chunk = buf[off:off + protocol.MAX_CHUNK]
            self._command(Cmd.SET_CUSTOM_LED, offset=off, payload=bytes(chunk),
                          length=len(chunk))

    def read_key_colors(self) -> list[tuple[int, int, int]]:
        """Read the custom per-key buffer (cmd 0x22), at full scale.

        Unlike :meth:`read_key_framebuffer` this is what we wrote, not dimmed by
        the brightness, so it can be changed and written back.
        """
        self.start_session()
        raw = bytearray()
        for off in range(0, CUSTOM_LED_SIZE, protocol.MAX_CHUNK):
            ln = min(protocol.MAX_CHUNK, CUSTOM_LED_SIZE - off)
            raw += self._command(Cmd.GET_CUSTOM_LED, offset=off, length=ln)[:ln]
        return [(raw[i], raw[i + 1], raw[i + 2]) for i in range(0, CUSTOM_LED_SIZE, 3)]

    def update_key_colors(self, changes: dict[int, tuple[int, int, int]], *,
                          brightness: int | None = None) -> None:
        """Recolour only the given LEDs (index -> rgb), leaving the others alone.

        Coming from another backlight mode there is no custom picture to keep, so
        the other keys start dark. ``brightness=None`` keeps the current level
        unless nothing would be visible.
        """
        current = self.get_backlight()
        custom = current["mode"] == BACKLIGHT_MODE_CUSTOM
        pixels = self.read_key_colors() if custom else [(0, 0, 0)] * (CUSTOM_LED_SIZE // 3)
        for index, rgb in changes.items():
            pixels[index] = rgb
        if brightness is None and not current["brightness"]:
            brightness = DEFAULT_KEY_BRIGHTNESS
        self.set_key_colors(pixels, set_mode=not custom or brightness is not None,
                            brightness=brightness)

    def read_key_framebuffer(self) -> list[tuple[int, int, int]]:
        """Read the live rendered per-key colours (cmd 0x34). Returns (r,g,b) list.

        This mirrors whatever the firmware is currently showing (any effect),
        not just our custom buffer. LEDs with no physical key read as (0,0,0).
        """
        self.start_session()
        total = KEY_LED_COUNT * 3
        raw = bytearray()
        for off in range(0, total, protocol.MAX_CHUNK):
            ln = min(protocol.MAX_CHUNK, total - off)
            raw += self._command(Cmd.GET_KEY_FRAMEBUFFER, offset=off, length=ln)[:ln]
        return [(raw[i], raw[i + 1], raw[i + 2]) for i in range(0, total, 3)]

    def animate_keys(self, frame_fn: object, *, fps: float = 18.0,
                     seconds: float = 0.0, brightness: int | None = None) -> None:
        """Run a host-computed per-key animation (no flash wear).

        ``frame_fn(elapsed_seconds)`` returns an iterable of (r,g,b). Custom mode
        is set once up front. ``seconds=0`` loops until KeyboardInterrupt.
        """
        self.set_backlight(mode=BACKLIGHT_MODE_CUSTOM, brightness=brightness)
        period = 1.0 / fps if fps > 0 else 0.0
        start = time.monotonic()
        while True:
            elapsed = time.monotonic() - start
            if seconds and elapsed >= seconds:
                return
            self.start_session()
            self.set_key_colors(frame_fn(elapsed))
            if period:
                time.sleep(period)

    # --- screen ------------------------------------------------------------
    def set_screen_mode_custom(self, brightness: int | None = None) -> None:
        """Put the screen in Custom mode so our image/stream is shown."""
        b = self.read_function_block()
        b[FIELD["LedTFTMode"]] = SCREEN_MODE_CUSTOM
        if brightness is not None:
            b[FIELD["LedTFTBrightness"]] = max(0, min(255, brightness))
        elif b[FIELD["LedTFTBrightness"]] == 0:
            info = self.info()
            b[FIELD["LedTFTBrightness"]] = info.dot_screen_max_brightness or 255
        self.write_function_block(bytes(b))

    def show_image(self, pixels, *, set_mode: bool = True) -> None:
        """Write a persistent 6x6 image (RGB888, 0x3B). Survives unplugging.

        Reproduces the hardware-verified capture: two chunks at offsets 0 and 56,
        each with the length byte fixed at 56.
        """
        if set_mode:
            self.set_screen_mode_custom()
        self.start_session()
        buf = codec.to_rgb888(pixels)
        for off in (0, protocol.MAX_CHUNK):
            self._command(Cmd.SET_DOTSCREEN, offset=off,
                          payload=buf[off:off + protocol.MAX_CHUNK],
                          length=protocol.MAX_CHUNK)

    def read_screen_image(self) -> list[tuple[int, int, int]]:
        """Read back the persistent 6x6 image (cmd 0x3a). Returns 36 (r,g,b).

        This reads the image stored by ``show_image``/``0x3B``; it does not see
        frames pushed through the volatile streaming path.
        """
        self.start_session()
        raw = bytearray()
        for off, ln in ((0, protocol.MAX_CHUNK), (protocol.MAX_CHUNK, codec.RGB888_SIZE - protocol.MAX_CHUNK)):
            raw += self._command(Cmd.GET_DOTSCREEN, offset=off, length=ln)[:ln]
        return [(raw[i], raw[i + 1], raw[i + 2]) for i in range(0, codec.RGB888_SIZE, 3)]

    def stream_frame(self, pixels) -> None:
        """Push one volatile frame (RGB565-LE, 0x3C). No flash write."""
        buf = codec.to_rgb565(pixels)
        self._command(Cmd.SYNC_DOT_START, offset=0, payload=buf[0:protocol.MAX_CHUNK],
                      length=protocol.MAX_CHUNK)
        self._command(Cmd.SYNC_DOT_START, offset=protocol.MAX_CHUNK,
                      payload=buf[protocol.MAX_CHUNK:], length=len(buf) - protocol.MAX_CHUNK)

    def stream_animation(self, frames, *, fps: float = 15.0, loops: int = 0,
                         set_mode: bool = True, restore_firmware: bool = False) -> None:
        """Animate by streaming frames continuously. Blocks until done/Ctrl-C.

        ``loops=0`` means loop forever. Animations must use this path, never the
        persistent ``0x3B`` write, which would wear the flash out.
        """
        if set_mode:
            self.set_screen_mode_custom()
        period = 1.0 / fps if fps > 0 else 0.0
        count = 0
        try:
            while loops == 0 or count < loops:
                for frame in frames:
                    self.start_session()  # keep the session alive during long runs
                    self.stream_frame(frame)
                    if period:
                        time.sleep(period)
                count += 1
        finally:
            if restore_firmware:
                self._command(Cmd.SYNC_DOT_END)

    # --- macro -------------------------------------------------------------
    def read_macro_raw(self) -> bytes:
        """Dump the raw macro area (for backup). Decoding is not done here."""
        self.start_session()
        info = self.info()
        total = max(info.macro_size, protocol.MAX_CHUNK)
        out = bytearray()
        for off, size in protocol.chunk_offsets(total):
            data = self._command(Cmd.GET_MACRO, offset=off, length=size)
            out.extend(data[:size])
        return bytes(out)

    # --- backup ------------------------------------------------------------
    def backup(self) -> dict[str, object]:
        """Read every writable area into a JSON-serialisable snapshot."""
        info = self.info(refresh=True)
        block = self.read_function_block()
        macro = self.read_macro_raw()
        return {
            "info": asdict(info),
            "function_block_hex": block.hex(),
            "macro_hex": macro.hex(),
            "battery": self.battery(),
        }
