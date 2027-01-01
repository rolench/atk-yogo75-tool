"""Finding and talking to the vendor HID interface.

Three backends, picked automatically by :func:`open_first`:

* **Linux** — a ``/dev/hidraw*`` node, chosen by reading its report descriptor
  from sysfs and matching the ``0xFF60`` usage page (not a fixed ``hidrawN``
  number, which changes on replug). No extra dependency.
* **Windows / macOS** — :class:`HidapiTransport`, via the ``hid`` (hidapi)
  package, the same way the old Windows scripts did it.
* **WSL** — :class:`WslBridgeTransport`. WSL cannot see USB HID, so it launches a
  tiny helper under Windows ``python.exe`` (:mod:`atk_yogo._winbridge`, which
  only needs ``hid``) and relays raw 64-byte packets over a pipe. All the real
  logic stays in WSL, so image/GIF paths need no translation — only bytes cross.

In every case the node exposes neither keystrokes nor the mouse, only the
vendor configuration channel.
"""

from __future__ import annotations

import glob
import os
import sys
from dataclasses import dataclass
from typing import Self

from atk_yogo.protocol import REPORT_SIZE, USAGE, USAGE_PAGE, VENDOR_ID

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
    path: str  # /dev/hidrawN, or the hidapi path on Windows/macOS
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


_NO_DEVICE_MSG = (
    "no ATK vendor HID interface found (usagePage 0xFF60). Is the keyboard "
    "connected by cable or 2.4 GHz dongle, and switched off Bluetooth? "
    "Over Bluetooth this channel does not exist."
)


class HidapiTransport:
    """Blocking read/write via the ``hid`` (hidapi) package — Windows and macOS.

    Mirrors the Linux backend's interface. Writes prepend the 0x00 report-id byte
    that hidapi wants for unnumbered reports; reads return the 64-byte report or
    ``None`` on timeout. The ``hid`` package is imported lazily so Linux users
    never need it.
    """

    def __init__(self, timeout_ms: int = 1000, vendor_id: int = VENDOR_ID):
        self.timeout_ms = timeout_ms
        self.vendor_id = vendor_id
        self._dev: object | None = None

    def __enter__(self) -> Self:
        self.open()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def open(self) -> None:
        try:
            import hid
        except ImportError as exc:
            raise TransportError(
                "the 'hidapi' package is required on this platform; "
                "install it with 'pip install hidapi'"
            ) from exc
        candidates = [
            d for d in hid.enumerate(self.vendor_id, 0)
            if d.get("usage_page") == USAGE_PAGE and d.get("usage") == USAGE
        ]
        if not candidates:
            raise NoDeviceError(_NO_DEVICE_MSG)
        dev = hid.device()
        dev.open_path(candidates[0]["path"])
        dev.set_nonblocking(0)
        self._dev = dev
        while dev.read(REPORT_SIZE, timeout_ms=20):  # drain queued reports
            pass

    def close(self) -> None:
        if self._dev is not None:
            self._dev.close()
            self._dev = None

    def write(self, report: bytes) -> None:
        if self._dev is None:
            raise TransportError("transport not open")
        n = self._dev.write(b"\x00" + report)
        if n is not None and n < 0:
            raise TransportError(f"hidapi write error ({n})")

    def read(self, timeout_ms: int | None = None) -> bytes | None:
        if self._dev is None:
            raise TransportError("transport not open")
        t = self.timeout_ms if timeout_ms is None else timeout_ms
        data = self._dev.read(REPORT_SIZE, timeout_ms=t)
        return bytes(data) if data else None


class WslBridgeTransport:
    """Relay packets to the keyboard through a helper run under Windows python.exe.

    WSL has no USB-HID access, so the bytes are forwarded to
    :mod:`atk_yogo._winbridge` (started with ``python.exe``), which opens the
    device via hidapi on the Windows side. Only ``hid`` needs to be installed on
    Windows Python; everything else runs in WSL.
    """

    def __init__(self, timeout_ms: int = 1000):
        self.timeout_ms = timeout_ms
        self._proc: object | None = None

    def __enter__(self) -> Self:
        self.open()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def open(self) -> None:
        import subprocess

        script = os.path.join(os.path.dirname(__file__), "_winbridge.py")
        try:
            win_path = subprocess.check_output(["wslpath", "-w", script], text=True).strip()
        except (OSError, subprocess.SubprocessError) as exc:
            raise TransportError(f"cannot map the bridge path for Windows: {exc}") from exc
        try:
            proc = subprocess.Popen(
                ["python.exe", win_path],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
        except OSError as exc:
            raise TransportError(
                "cannot launch Windows 'python.exe' from WSL; is Windows interop "
                "enabled and Python installed on Windows?"
            ) from exc
        self._proc = proc
        ready = proc.stdout.read(1) if proc.stdout else b""
        if ready != b"\x01":
            err = (proc.stderr.read().decode(errors="replace").strip()
                   if proc.stderr else "")
            self.close()
            if "hid" in err and "install" in err:
                raise TransportError(err)
            raise NoDeviceError(err or _NO_DEVICE_MSG)

    def close(self) -> None:
        proc = self._proc
        if proc is None:
            return
        self._proc = None
        try:
            if proc.stdin:
                proc.stdin.write(b"Q")
                proc.stdin.flush()
                proc.stdin.close()
        except OSError:
            pass
        try:
            proc.terminate()
        except OSError:
            pass

    def write(self, report: bytes) -> None:
        if self._proc is None or self._proc.stdin is None:
            raise TransportError("bridge not open")
        try:
            self._proc.stdin.write(b"W" + report)
            self._proc.stdin.flush()
        except OSError as exc:
            raise TransportError(f"bridge write failed: {exc}") from exc

    def read(self, timeout_ms: int | None = None) -> bytes | None:
        if self._proc is None or self._proc.stdin is None or self._proc.stdout is None:
            raise TransportError("bridge not open")
        t = max(0, min(65535, int(self.timeout_ms if timeout_ms is None else timeout_ms)))
        try:
            self._proc.stdin.write(b"R" + bytes((t & 0xFF, (t >> 8) & 0xFF)))
            self._proc.stdin.flush()
            length = self._proc.stdout.read(1)
        except OSError as exc:
            raise TransportError(f"bridge read failed: {exc}") from exc
        if not length or length[0] == 0:
            return None
        return self._read_exact(self._proc.stdout, length[0])

    @staticmethod
    def _read_exact(stream: object, n: int) -> bytes | None:
        buf = b""
        while len(buf) < n:
            chunk = stream.read(n - len(buf))
            if not chunk:
                return buf or None
            buf += chunk
        return buf


def _is_wsl() -> bool:
    if os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"):
        return True
    try:
        with open("/proc/version") as fh:
            return "microsoft" in fh.read().lower()
    except OSError:
        return False


def _hidapi_nodes() -> list[HidNode]:
    try:
        import hid
    except ImportError as exc:
        raise TransportError(
            "the 'hidapi' package is required on this platform; "
            "install it with 'pip install hidapi'"
        ) from exc
    return [
        HidNode(os.fsdecode(d["path"]), d["vendor_id"], d["product_id"],
                d.get("product_string") or "")
        for d in hid.enumerate(VENDOR_ID, 0)
        if d.get("usage_page") == USAGE_PAGE and d.get("usage") == USAGE
    ]


def _wsl_nodes() -> list[HidNode]:
    import json
    import subprocess

    script = os.path.join(os.path.dirname(__file__), "_winbridge.py")
    try:
        win_path = subprocess.check_output(["wslpath", "-w", script], text=True).strip()
        res = subprocess.run(["python.exe", win_path, "--list"], check=False,
                             stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        raise TransportError(f"cannot run the Windows bridge: {exc}") from exc
    if res.returncode != 0:
        err = res.stderr.decode(errors="replace").strip()
        raise TransportError(err or f"Windows bridge exited with {res.returncode}")
    try:
        return [HidNode(**n) for n in json.loads(res.stdout)]
    except (ValueError, TypeError) as exc:
        raise TransportError("unexpected output from the Windows bridge") from exc


def list_nodes() -> list[HidNode]:
    """Vendor interfaces on this platform, using the same choice as open_first."""
    if _is_wsl():
        return _wsl_nodes()
    if sys.platform.startswith("linux"):
        return find_vendor_nodes()
    return _hidapi_nodes()


def open_first(timeout_ms: int = 1000) -> HidrawTransport | HidapiTransport | WslBridgeTransport:
    """Open the right backend for this platform, erroring clearly if none fits.

    WSL -> Windows bridge; native Linux -> hidraw; Windows/macOS -> hidapi.
    """
    if _is_wsl():
        return WslBridgeTransport(timeout_ms=timeout_ms)
    if sys.platform.startswith("linux"):
        nodes = find_vendor_nodes()
        if not nodes:
            raise NoDeviceError(_NO_DEVICE_MSG)
        return HidrawTransport(nodes[0].path, timeout_ms=timeout_ms)
    return HidapiTransport(timeout_ms=timeout_ms)
