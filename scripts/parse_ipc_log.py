#!/usr/bin/env python3
"""Parse a pasted Chrome DevTools console log (from the ATK HUB IPC hook,
see docs/04_console_hook_snippet.md) into structured events.

Usage:
    python3 parse_ipc_log.py log.txt
    pbpaste | python3 parse_ipc_log.py -   # read from stdin

The console hook prints lines like:
    [IPC->] some:channel [ {...}, ... ]
    [IPC<-] some:channel { ... }

DevTools console copy/paste often preserves the objects as JS-ish text
(single quotes, trailing commas, Uint8Array previews, etc.) rather than
strict JSON, so this parser is deliberately forgiving: it extracts the
channel name and, separately, hunts for anything that looks like a byte
array (comma-separated small integers, or hex pairs) so we can spot the
actual pixel/command payloads even if the surrounding object doesn't
parse as JSON.
"""
import re
import sys


EVENT_RE = re.compile(r"\[IPC(?:->|<-|\s*ERR)\]\s*(\S+)\s*(.*)")
BYTE_ARRAY_RE = re.compile(r"\[\s*(?:\d{1,3}\s*,\s*){3,}\d{1,3}\s*\]")
HEX_PAIRS_RE = re.compile(r"(?:[0-9a-fA-F]{2}[\s:,]){6,}[0-9a-fA-F]{2}")


def find_byte_arrays(text):
    found = []
    for m in BYTE_ARRAY_RE.finditer(text):
        nums = [int(x) for x in re.findall(r"\d+", m.group())]
        if all(0 <= n <= 255 for n in nums):
            found.append(nums)
    for m in HEX_PAIRS_RE.finditer(text):
        hexstr = re.sub(r"[\s:,]", "", m.group())
        if len(hexstr) % 2 == 0:
            found.append([int(hexstr[i:i+2], 16) for i in range(0, len(hexstr), 2)])
    return found


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "-"
    text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8", errors="ignore").read()

    channels = {}
    for line in text.splitlines():
        m = EVENT_RE.search(line)
        if not m:
            continue
        channel, rest = m.groups()
        channels.setdefault(channel, []).append(rest)

    if not channels:
        print("Nessun evento [IPC...] trovato. Assicurati di aver incollato l'output grezzo della console.")
        return

    print(f"Canali IPC osservati: {len(channels)}\n")
    for channel, occurrences in channels.items():
        print(f"=== {channel} ({len(occurrences)}x) ===")
        for occ in occurrences[:5]:
            print("  raw:", occ[:200])
            for arr in find_byte_arrays(occ):
                hexs = " ".join(f"{b:02x}" for b in arr)
                print(f"    bytes[{len(arr)}]: {hexs}")
        print()


if __name__ == "__main__":
    main()
