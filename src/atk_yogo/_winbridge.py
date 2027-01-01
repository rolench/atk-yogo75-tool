"""Windows-side HID relay for the WSL bridge (see :class:`WslBridgeTransport`).

WSL cannot open USB HID devices, so it runs this module with Windows ``python.exe``
and relays raw packets over stdio. All the real logic stays in WSL; this only
opens the vendor interface with hidapi and shuttles bytes. The only dependency it
needs on Windows Python is the ``hidapi`` package (imported as ``hid``).

Binary stdio protocol (little-endian), request -> reply:

    b"W" + 64 bytes    write the packet to the device        (no reply)
    b"R" + u16         read one report within timeout_ms ->  1 length byte
                                                             then that many bytes
                                                             (length 0 = timed out)
    b"Q" / EOF         quit

On start it writes a single ready byte ``0x01`` once the device is open, or a
message to stderr and a non-zero exit if it cannot open it.

With ``--list`` it instead prints the vendor interfaces as a JSON array and exits.
"""

from __future__ import annotations

import json
import os
import sys

REPORT_SIZE = 64
VENDOR_ID = 0x373B
USAGE_PAGE = 0xFF60
USAGE = 0x61


def _set_binary_stdio() -> None:
    """Stop Windows from translating CR/LF in the binary streams."""
    try:
        import msvcrt

        msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
        msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
    except (ImportError, OSError):
        pass


def _read_exact(stream, n: int) -> bytes | None:
    buf = b""
    while len(buf) < n:
        chunk = stream.read(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return buf


def main() -> int:
    _set_binary_stdio()
    inp, out, err = sys.stdin.buffer, sys.stdout.buffer, sys.stderr

    try:
        import hid
    except ImportError:
        err.write("atk bridge: the 'hidapi' package is not installed on Windows "
                   "Python. Run: pip install hidapi\n")
        err.flush()
        return 2

    candidates = [
        d for d in hid.enumerate(VENDOR_ID, 0)
        if d.get("usage_page") == USAGE_PAGE and d.get("usage") == USAGE
    ]
    if "--list" in sys.argv[1:]:
        nodes = [
            {
                "path": os.fsdecode(d["path"]),
                "vendor_id": d["vendor_id"],
                "product_id": d["product_id"],
                "product": d.get("product_string") or "",
            }
            for d in candidates
        ]
        out.write(json.dumps(nodes).encode("ascii"))
        out.flush()
        return 0
    if not candidates:
        err.write("atk bridge: no ATK vendor interface (usagePage 0xFF60) found "
                  "on Windows. Is the keyboard connected by cable or dongle?\n")
        err.flush()
        return 3

    dev = hid.device()
    dev.open_path(candidates[0]["path"])
    dev.set_nonblocking(0)
    while dev.read(REPORT_SIZE, timeout_ms=20):  # drain queued reports
        pass

    out.write(b"\x01")  # ready
    out.flush()

    try:
        while True:
            op = inp.read(1)
            if not op or op == b"Q":
                break
            if op == b"W":
                pkt = _read_exact(inp, REPORT_SIZE)
                if pkt is None:
                    break
                dev.write(b"\x00" + pkt)
            elif op == b"R":
                raw = _read_exact(inp, 2)
                if raw is None:
                    break
                timeout = raw[0] | (raw[1] << 8)
                data = bytes(dev.read(REPORT_SIZE, timeout_ms=timeout))
                out.write(bytes((len(data),)) + data)
                out.flush()
            # unknown opcodes are ignored
    finally:
        dev.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
