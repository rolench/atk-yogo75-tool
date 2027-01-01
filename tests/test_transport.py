"""Device listing: platform choice and bridge output, without hardware."""

import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from atk_yogo import transport
from atk_yogo.protocol import USAGE, USAGE_PAGE, VENDOR_ID

PATH = r"\\?\HID#VID_373B&PID_119B&MI_01#x"


def _fake_bridge(monkeypatch, returncode=0, stdout=b"", stderr=b""):
    monkeypatch.setattr(transport, "_is_wsl", lambda: True)
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: "C:\\bridge.py\n")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=returncode, stdout=stdout, stderr=stderr))


def test_wsl_lists_through_the_bridge(monkeypatch):
    node = {"path": PATH, "vendor_id": VENDOR_ID, "product_id": 0x119B, "product": "Yogo"}
    _fake_bridge(monkeypatch, stdout=json.dumps([node]).encode())
    assert transport.list_nodes() == [transport.HidNode(**node)]


def test_wsl_bridge_failure_is_reported(monkeypatch):
    _fake_bridge(monkeypatch, returncode=2, stderr=b"Run: pip install hidapi")
    with pytest.raises(transport.TransportError, match="pip install hidapi"):
        transport.list_nodes()


def test_windows_lists_only_the_vendor_interface(monkeypatch):
    base = {"path": PATH.encode(), "vendor_id": VENDOR_ID, "product_id": 0x119B,
            "product_string": "Yogo"}
    found = [{**base, "usage_page": USAGE_PAGE, "usage": USAGE},
             {**base, "usage_page": 1, "usage": 6}]
    monkeypatch.setattr(transport, "_is_wsl", lambda: False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "hid", SimpleNamespace(enumerate=lambda *a: found))
    assert [n.path for n in transport.list_nodes()] == [PATH]
