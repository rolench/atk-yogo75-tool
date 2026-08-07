#!/usr/bin/env python3
"""Enumerate HID devices and help identify the ATK Yogo 75 Pro.

Usage:
    python3 find_device.py            # list all HID devices
    python3 find_device.py atk        # filter by substring (case-insensitive)
    python3 find_device.py --vid 0x1234 --pid 0x5678
"""
import argparse
import sys

import hid


def matches(dev, needle):
    if not needle:
        return True
    needle = needle.lower()
    fields = [
        dev.get("manufacturer_string") or "",
        dev.get("product_string") or "",
    ]
    return any(needle in f.lower() for f in fields)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("needle", nargs="?", help="substring to filter product/manufacturer name")
    parser.add_argument("--vid", type=lambda x: int(x, 0), default=None)
    parser.add_argument("--pid", type=lambda x: int(x, 0), default=None)
    args = parser.parse_args()

    devices = hid.enumerate()
    if not devices:
        print("Nessun dispositivo HID trovato (o accesso negato: su Linux serve permesso su /dev/hidraw*).")
        sys.exit(1)

    found = 0
    for dev in devices:
        if args.vid is not None and dev["vendor_id"] != args.vid:
            continue
        if args.pid is not None and dev["product_id"] != args.pid:
            continue
        if not matches(dev, args.needle):
            continue
        found += 1
        print(f"VID=0x{dev['vendor_id']:04x} PID=0x{dev['product_id']:04x} "
              f"usage_page=0x{dev.get('usage_page', 0):04x} usage=0x{dev.get('usage', 0):04x}")
        print(f"  manufacturer: {dev.get('manufacturer_string')}")
        print(f"  product:      {dev.get('product_string')}")
        print(f"  path:         {dev.get('path')}")
        print(f"  serial:       {dev.get('serial_number')}")
        print(f"  interface:    {dev.get('interface_number')}")
        print()

    if found == 0:
        print("Nessun dispositivo corrispondente ai filtri.")


if __name__ == "__main__":
    main()
