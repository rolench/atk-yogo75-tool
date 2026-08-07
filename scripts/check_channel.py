#!/usr/bin/env python3
"""Report whether the vendor config channel that drives the dot-matrix
screen is reachable right now, and over which transport.

The screen is driven through a vendor-specific HID collection
(usagePage 0xFF60, usage 0x61). Over USB it is definitely there. Whether
the keyboard also exposes it when connected over Bluetooth is the open
question this script exists to answer: run it once on USB, once on
Bluetooth, and compare.

Windows spells the transport into the device path, which is the only
reliable way to tell them apart: USB interfaces look like
`HID#VID_373B&PID_119B&MI_01#...`, while Bluetooth ones carry `BTHLE`,
`BTHENUM` or `Dev_VID` instead.

    python3 check_channel.py
"""
import sys

ATK_VID = 0x373B
CONFIG_USAGE_PAGE = 0xFF60
CONFIG_USAGE = 0x61


def transport_of(path):
    p = path.decode(errors="replace").upper()
    # 00001812-... is the standard BLE HID-over-GATT service UUID, which is
    # how a Bluetooth-connected keyboard actually shows up here.
    if "00001812-0000-1000-8000-00805F9B34FB" in p or "BTHLE" in p or "BTHENUM" in p:
        return "Bluetooth"
    if "VID_" in p and "MI_" in p:
        return "USB"
    return "sconosciuto"


def is_ours(d):
    """Match by VID *or* product name: over BLE the device comes through the
    HID-over-GATT service and Windows reports vid/pid as 0000:0000, so a
    VID-only filter silently reports 'keyboard not found' when it is in fact
    connected and typing."""
    return d["vendor_id"] == ATK_VID or "yogo" in (d["product_string"] or "").lower()


def main():
    import hid

    devices = [d for d in hid.enumerate() if is_ours(d)]
    if not devices:
        print("No ATK device (VID 0x373B) visible.")
        print("If you are on Bluetooth: the keyboard may be paired but not connected,")
        print("or Windows exposes no HID interfaces for it on that side at all.")
        return 1

    print(f"ATK HID interfaces visible: {len(devices)}\n")
    by_transport = {}
    config_channels = []
    for d in devices:
        t = transport_of(d["path"])
        by_transport.setdefault(t, []).append(d)
        is_config = d["usage_page"] == CONFIG_USAGE_PAGE and d["usage"] == CONFIG_USAGE
        if is_config:
            config_channels.append((t, d))
        print(f"  [{t:9}] pid=0x{d['product_id']:04x} "
              f"usage_page=0x{d['usage_page']:04x} usage=0x{d['usage']:02x}"
              f"{'   <-- CONFIG CHANNEL' if is_config else ''}")

    print(f"\nTransports present: {', '.join(sorted(by_transport))}")

    if not config_channels:
        print("\nRESULT: config channel 0xFF60/0x61 NOT present.")
        print("The screen cannot be driven over this transport.")
        return 2

    print(f"\nRESULT: config channel found on "
          f"{', '.join(sorted({t for t, _ in config_channels}))}.")

    # Finding the collection isn't proof the firmware answers on it, so
    # actually talk to it: a ping that gets ACKed is the real test.
    for t, d in config_channels:
        print(f"\nTrying to actually talk to it over {t}...")
        try:
            from send_image import AtkDotScreen
            with AtkDotScreen(vid=ATK_VID, pid=d["product_id"]) as screen:
                screen.send_ping()
            print(f"  OK: ping acknowledged (ACK). The screen is drivable over {t}.")
        except Exception as exc:
            print(f"  FAILED: {exc}")
            print(f"  The channel exists but does not answer over {t}.")
            return 3
    return 0


if __name__ == "__main__":
    sys.path.insert(0, __file__.rsplit("check_channel.py", 1)[0] or ".")
    sys.exit(main())
