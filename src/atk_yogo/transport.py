"""Finding and talking to the vendor HID interface.

On Linux the vendor channel is a ``/dev/hidraw*`` node; we pick it by reading
its report descriptor from sysfs and matching the ``0xFF60`` usage page, rather
than trusting a fixed ``hidrawN`` number (which changes on replug). The same
node exposes neither keystrokes nor the mouse — only the configuration channel.

A hidapi backend is provided too, for Windows/macOS, but it is optional.
"""

from __future__ import annotations

import glob
import os
from dataclasses import dataclass
from typing import Self

from atk_yogo.protocol import REPORT_SIZE, VENDOR_ID

# The descriptor bytes that open the vendor collection: Usage Page 0xFF60,
# Usage 0x61 (06 60 FF 09 61). Matching this is how we tell interface 1 apart.
_VENDOR_DESCRIPTOR_MARK = bytes((0x06, 0x60, 0xFF, 0x09, 0x61))


class TransportError(Exception):
    """The device is missing, unreadable, or not answering."""


class PermissionErrorHint(TransportError):
    """Raised when the node exists but we cannot open it (the Linux root issue)."""


class NoDeviceError(TransportError):
    """No vendor HID interface is present (keyboard absent, off, or on Bluetooth)."""


@dataclass(frozen=True)
class HidNode:
    path: str  # /dev/hidrawN
    vendor_id: int
    product_id: int
    product: str


def _sys_u16(node_dir: str, name: str) -> int:
    try:
        with open(os.path.join(node_dir, "device", name)) as fh:
            return int(fh.read().strip(), 16)
    except (OSError, ValueError):
        return 0


def _product_name(node_dir: str) -> str:
    # The USB product string lives a few levels up; best-effort only.
    try:
        uevent = os.path.join(node_dir, "device", "uevent")
        with open(uevent) as fh:
            for line in fh:
                if line.startswith("HID_NAME="):
                    return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def find_vendor_nodes() -> list[HidNode]:
    """All hidraw nodes that expose the ATK vendor configuration collection."""
    nodes: list[HidNode] = []
    for sys_path in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        desc = os.path.join(sys_path, "device", "report_descriptor")
        try:
            with open(desc, "rb") as fh:
                descriptor = fh.read()
        except OSError:
            continue
        if _VENDOR_DESCRIPTOR_MARK not in descriptor:
            continue
        name = os.path.join("/dev", os.path.basename(sys_path))
        _sys_u16(sys_path, "../idVendor") or VENDOR_ID
        nodes.append(
            HidNode(
                path=name,
                vendor_id=VENDOR_ID,
                product_id=0,
                product=_product_name(sys_path),
            )
        )
    return nodes


class HidrawTransport:
    """Blocking read/write over a Linux ``/dev/hidraw`` node.

    Writes prepend the mandatory 0x00 report-id byte (the device uses unnumbered
    reports); reads return the 64-byte report. Intended to be used as a context
    manager so the file descriptor is always closed.
    """

    def __init__(self, path: str, timeout_ms: int = 1000):
        self.path = path
        self.timeout_ms = timeout_ms
        self._fd: int | None = None

    def __enter__(self) -> Self:
        self.open()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def open(self) -> None:
        try:
            self._fd = os.open(self.path, os.O_RDWR)
        except PermissionError as exc:
            raise PermissionErrorHint(
                f"cannot open {self.path}: permission denied. On Linux the vendor "
                f"HID node is root-only by default. Grant access with "
                f"'sudo setfacl -m u:$USER:rw {self.path}' (temporary, cleared on "
                f"replug) or a udev rule on usagePage 0xFF60."
            ) from exc
        except FileNotFoundError as exc:
            raise TransportError(f"{self.path} does not exist") from exc
        self._drain()

    def close(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None

    def _drain(self) -> None:
        """Discard any queued unsolicited reports so they aren't mistaken for ACKs."""
        import select

        assert self._fd is not None
        while True:
            r, _, _ = select.select([self._fd], [], [], 0)
            if not r:
                break
            try:
                os.read(self._fd, REPORT_SIZE)
            except OSError:
                break

    def write(self, report: bytes) -> None:
        if self._fd is None:
            raise TransportError("transport not open")
        n = os.write(self._fd, b"\x00" + report)
        if n < len(report) + 1:
            raise TransportError(f"short write ({n} bytes)")

    def read(self, timeout_ms: int | None = None) -> bytes | None:
        """Read one report, or None on timeout."""
        import select

        if self._fd is None:
            raise TransportError("transport not open")
        t = (self.timeout_ms if timeout_ms is None else timeout_ms) / 1000.0
        r, _, _ = select.select([self._fd], [], [], t)
        if not r:
            return None
        data = os.read(self._fd, REPORT_SIZE)
        return data or None


def open_first(timeout_ms: int = 1000) -> HidrawTransport:
    """Open the first available vendor node, with a helpful error if there is none."""
    nodes = find_vendor_nodes()
    if not nodes:
        raise NoDeviceError(
            "no ATK vendor HID interface found (usagePage 0xFF60). Is the keyboard "
            "connected by cable or 2.4 GHz dongle, and switched off Bluetooth? "
            "Over Bluetooth this channel does not exist."
        )
    return HidrawTransport(nodes[0].path, timeout_ms=timeout_ms)
