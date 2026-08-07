#!/usr/bin/env python3
"""Send a static custom image to the ATK Yogo 75 Pro dot-matrix screen.

Protocol reverse-engineered from a real USB capture (Wireshark + USBPcap)
of ATK HUB's "Dot Matrix Screen Editor": see docs/00_plan.md for the full
writeup. Summary:

- Screen is a 6x6 grid, row-major, 3 bytes per pixel (RGB888) = 108 bytes.
- Sent as HID output reports of 64 bytes each:
    byte0: 0xaa (magic)
    byte1: 0x3b (write dot-matrix image chunk)
    byte2: chunk offset (low byte) into the 108-byte pixel buffer
    byte3: 0x00 (offset high byte, unused for this small buffer)
    byte4: length of this chunk's payload (56, except possibly the last)
    byte5: session sequence counter (just increments per packet)
    byte6: 0x00 (reserved)
    byte7: 0x00 (0x55 in the device's ACK response)
    bytes[8:64]: up to 56 bytes of pixel data for this chunk
- 108 bytes doesn't fit in one 56-byte chunk, so it's sent as 2 chunks
  (offsets 0 and 56, second chunk padded with zeros).
- No explicit "commit" packet was observed: every chunk write updates the
  screen immediately (ATK HUB's live preview while drawing).

Usage:
    python3 send_image.py image.png --vid 0x373b --pid 0xXXXX
    python3 send_image.py --selftest    # verify packet building against
                                         # the real captured bytes, no device needed
"""
import argparse
import sys

from PIL import Image

MAGIC = 0xAA
CMD_PING = 0x10
CMD_WRITE_IMAGE = 0x3B
REPORT_SIZE = 64
HEADER_SIZE = 8
CHUNK_PAYLOAD_SIZE = REPORT_SIZE - HEADER_SIZE  # 56
GRID_SIZE = 6
PIXEL_BUFFER_SIZE = GRID_SIZE * GRID_SIZE * 3  # 108


def image_to_pixel_buffer(path):
    im = Image.open(path).convert("RGB").resize((GRID_SIZE, GRID_SIZE), Image.NEAREST)
    px = im.load()
    buf = bytearray()
    for y in range(GRID_SIZE):
        for x in range(GRID_SIZE):
            r, g, b = px[x, y]
            buf.extend((r, g, b))
    assert len(buf) == PIXEL_BUFFER_SIZE
    return bytes(buf)


def build_ping(seq):
    """Session keepalive/handshake packet observed in every real capture
    right before ATK HUB writes anything to the device. Skipping this was
    almost certainly what left the screen stuck black after our first test:
    always send it before any write."""
    return bytes([MAGIC, CMD_PING, 0x00, 0x00, 0x00, seq & 0xFF, 0x00, 0x00]) + b"\x00" * CHUNK_PAYLOAD_SIZE


def build_chunks(pixel_buffer, seq_start=0):
    """Split a pixel buffer into 64-byte HID reports, per the reverse-engineered protocol."""
    reports = []
    seq = seq_start
    for offset in range(0, len(pixel_buffer), CHUNK_PAYLOAD_SIZE):
        chunk = pixel_buffer[offset:offset + CHUNK_PAYLOAD_SIZE]
        padded_chunk = chunk.ljust(CHUNK_PAYLOAD_SIZE, b"\x00")
        header = bytes([
            MAGIC,
            CMD_WRITE_IMAGE,
            offset & 0xFF,
            (offset >> 8) & 0xFF,
            CHUNK_PAYLOAD_SIZE & 0xFF,  # always 56, even for a short/last chunk
            seq & 0xFF,
            0x00,
            0x00,
        ])
        reports.append(header + padded_chunk)
        seq += 1
    return reports


def selftest():
    """Rebuild the exact two packets we captured for the red plus-shape
    drawing and diff against the real bytes, to verify our understanding of
    the protocol before ever touching hardware.

    The real bytes live in fixtures/red_plus_capture.txt (extracted once
    from captures/yogo_custom.pcap via analyze_capture.py and frozen
    there) rather than being re-read from the capture file live, because
    that file gets overwritten every time a new capture is taken."""
    from pathlib import Path

    fixture = Path(__file__).resolve().parent / "fixtures" / "red_plus_capture.txt"
    captured = [bytes.fromhex(line.strip()) for line in fixture.read_text().splitlines() if line.strip()]

    # Reconstruct the 6x6 grid drawn in the screenshot: red (245,34,45) at
    # (row,col) = (1,1) (1,2) (2,0) (3,1) (4,1) (4,2) (4,3), black elsewhere.
    red = (245, 34, 45)
    black = (0, 0, 0)
    grid = [[black] * GRID_SIZE for _ in range(GRID_SIZE)]
    for r, c in [(1, 1), (1, 2), (2, 0), (3, 1), (4, 1), (4, 2), (4, 3)]:
        grid[r][c] = red

    buf = bytearray()
    for row in grid:
        for r, g, b in row:
            buf.extend((r, g, b))
    buf = bytes(buf)

    reports = build_chunks(buf, seq_start=0x78)

    ok = True
    for i, (mine, real) in enumerate(zip(reports, captured)):
        match = mine == real
        ok &= match
        print(f"chunk {i}: {'OK' if match else 'MISMATCH'}")
        if not match:
            print("  mine: ", mine.hex())
            print("  real: ", real.hex())

    print("SELFTEST", "PASSED" if ok else "FAILED")
    return ok


class AtkDotScreen:
    """Handle to the ATK Yogo 75 Pro dot-matrix screen's vendor HID channel.

    Encapsulates everything that had to be reverse-engineered/debugged the
    hard way: picking the right HID interface, the Windows report-ID
    prefix quirk, draining stale queued reports, a monotonic per-session
    sequence counter, and verifying ACKs instead of writing blind.
    """

    def __init__(self, vid=0x373B, pid=None):
        import hid  # imported lazily: not installed/needed for --selftest

        if pid is None:
            raise ValueError("pid richiesto (trova il PID con find_device.py o Device Manager)")

        candidates = [
            d for d in hid.enumerate(vid, pid)
            if d.get("usage_page") == 0xFF60 and d.get("usage") == 0x61
        ]
        if not candidates:
            raise RuntimeError(
                "Nessuna interfaccia con usagePage=0xFF60/usage=0x61 trovata per questo VID/PID. "
                "Esegui find_device.py per controllare le interfacce disponibili."
            )

        self._device = hid.device()
        self._device.open_path(candidates[0]["path"])
        self._device.set_nonblocking(0)
        self._seq = 0
        self._drain_pending_reports()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self._device.close()

    def _drain_pending_reports(self):
        """Discard any unsolicited/queued input reports (e.g. periodic
        heartbeats) sitting in the buffer, so they don't get mistaken for
        the ACK to our own write."""
        while self._device.read(REPORT_SIZE, timeout_ms=20):
            pass

    def _next_seq(self):
        self._seq += 1
        return self._seq

    def _write_and_wait_ack(self, report, label, attempts=5):
        # hidapi on Windows requires a leading dummy 0x00 "report ID" byte
        # for devices that don't use numbered reports at the USB HID
        # descriptor level (ours doesn't: the real wire bytes always start
        # with 0xaa, confirmed from the capture). This 0x00 is an API-level
        # convention consumed by the driver, not something that appears on
        # the wire.
        n = self._device.write(b"\x00" + report)
        if n < 0:
            raise RuntimeError(f"device.write() ha restituito errore ({n}) per {label}")
        cmd = report[1]
        resp = None
        for _ in range(attempts):
            resp = self._device.read(REPORT_SIZE, timeout_ms=500)
            if not resp:
                break
            # Ignore unrelated/unsolicited reports; only accept a matching
            # ACK for the command we just sent.
            if resp[0] == MAGIC and resp[1] == cmd and resp[7] == 0x55:
                return resp
        raise RuntimeError(
            f"Nessun ACK valido ricevuto per il pacchetto {label} entro {attempts} tentativi "
            f"(ultima risposta: {bytes(resp).hex() if resp else 'nessuna'}). "
            "Mi fermo qui invece di continuare alla cieca - "
            "il device potrebbe non essere nello stato atteso."
        )

    def send_ping(self):
        self._write_and_wait_ack(build_ping(seq=self._next_seq()), "ping")

    def send_pixel_buffer(self, buf):
        """Send a full 108-byte RGB888 6x6 pixel buffer as chunked writes."""
        assert len(buf) == PIXEL_BUFFER_SIZE
        for offset in range(0, len(buf), CHUNK_PAYLOAD_SIZE):
            chunk = buf[offset:offset + CHUNK_PAYLOAD_SIZE].ljust(CHUNK_PAYLOAD_SIZE, b"\x00")
            report = bytes([
                MAGIC, CMD_WRITE_IMAGE,
                offset & 0xFF, (offset >> 8) & 0xFF,
                CHUNK_PAYLOAD_SIZE & 0xFF,
                self._next_seq() & 0xFF,
                0x00, 0x00,
            ]) + chunk
            self._write_and_wait_ack(report, f"chunk immagine offset={offset}")

    def show_image(self, pixel_buffer):
        self.send_ping()
        self.send_pixel_buffer(pixel_buffer)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("image", nargs="?", help="image file (any size/format, resized to 6x6)")
    parser.add_argument("--vid", type=lambda x: int(x, 0), default=0x373B)
    parser.add_argument("--pid", type=lambda x: int(x, 0), default=None)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()

    if args.selftest:
        sys.exit(0 if selftest() else 1)

    if not args.image or args.pid is None:
        parser.error("serve un'immagine e --pid (trova il PID con find_device.py o Device Manager)")

    buf = image_to_pixel_buffer(args.image)
    with AtkDotScreen(vid=args.vid, pid=args.pid) as screen:
        screen.show_image(buf)
    print(f"Inviata immagine 6x6 ({len(buf)} byte), tutti i pacchetti confermati (ACK).")


if __name__ == "__main__":
    main()
