#!/usr/bin/env python3
"""Extract USB HID transfer payloads from a Wireshark/USBPcap capture.

Requires `tshark` to be installed (part of Wireshark). Install with:
    sudo apt-get install -y tshark

Usage:
    python3 analyze_capture.py capture.pcap
    python3 analyze_capture.py capture.pcap --vid 0x1234 --pid 0x5678
    python3 analyze_capture.py capture.pcap --min-len 8
"""
import argparse
import json
import shutil
import subprocess
import sys


FIELDS = [
    "frame.number",
    "frame.time_relative",
    "usb.src",
    "usb.dst",
    "usb.transfer_type",
    "usb.data_len",
    "usb.capdata",
    "usbhid.data",
]


def check_tshark():
    if shutil.which("tshark") is None:
        print("tshark not found. Install it with: sudo apt-get install -y tshark", file=sys.stderr)
        sys.exit(1)


def run_tshark(pcap_path, display_filter):
    check_tshark()
    cmd = ["tshark", "-r", pcap_path, "-T", "json"]
    if display_filter:
        cmd += ["-Y", display_filter]
    for field in FIELDS:
        cmd += ["-e", field]
    # -T json with -e is not valid combo in older tshark; fall back to fields format
    cmd = ["tshark", "-r", pcap_path, "-T", "fields"]
    if display_filter:
        cmd += ["-Y", display_filter]
    for field in FIELDS:
        cmd += ["-e", field]
    cmd += ["-E", "separator=|"]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print("Errore tshark:", result.stderr, file=sys.stderr)
        sys.exit(1)
    return result.stdout.splitlines()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pcap")
    parser.add_argument("--vid", type=lambda x: int(x, 0), default=None)
    parser.add_argument("--pid", type=lambda x: int(x, 0), default=None)
    parser.add_argument("--min-len", type=int, default=1,
                         help="ignore packets carrying fewer than N bytes of data")
    args = parser.parse_args()

    display_filter = "usb.data_len > 0"
    if args.vid is not None or args.pid is not None:
        # USBPcap frames carry the device address, not VID/PID directly per-packet
        # in all tshark versions; if this filter yields nothing, drop --vid/--pid
        # and inspect usb.src/usb.dst manually to map addresses to your device.
        pass

    lines = run_tshark(args.pcap, display_filter)
    seen = {}
    for line in lines:
        parts = line.split("|")
        if len(parts) < len(FIELDS):
            continue
        num, t, src, dst, ttype, dlen, capdata, hiddata = parts[:8]
        payload = hiddata or capdata
        if not payload:
            continue
        nbytes = len(payload.replace(":", "")) // 2
        if nbytes < args.min_len:
            continue
        print(f"#{num:>5} t={float(t):8.4f}s {src:>10} -> {dst:<10} "
              f"type={ttype} len={dlen:>4} data={payload}")
        seen[payload] = seen.get(payload, 0) + 1

    print("\n--- Most frequent payloads (likely keep-alive/polling, safe to ignore) ---")
    for payload, count in sorted(seen.items(), key=lambda kv: -kv[1])[:10]:
        print(f"{count:>4}x  {payload}")


if __name__ == "__main__":
    main()
