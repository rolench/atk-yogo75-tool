# CLAUDE.md

Instructions for Claude Code working on this repo. `README.md` is the user-facing
overview; this file carries what you need to work here without breaking anything.

## What this is

`atk`, a cross-platform CLI that drives the ATK Yogo 75 Pro over its vendor HID
channel (USB interface 1, usagePage `0xFF60`): the 6×6 screen, the per-key RGB
backlight, device info/backup, and macros. The protocol was reverse-engineered
clean-room from the ATK HUB v3 bundle and firmware 1.26, and is **confirmed on
hardware** (Linux, cable). Don't reinvent it — `protocol.py` and `device.py` are
the reference. The package lives in `src/atk_yogo/`.

Run it:
```bash
PYTHONPATH=src uv run --with click --with Pillow python -m atk_yogo info
uv run --with pytest --with click --with Pillow python -m pytest    # tests
uv run --with ruff ruff check src tests                             # lint
```

## Transport: one CLI, three backends

`transport.open_first()` picks by platform, and the layers above never care which:

- **Linux** → `/dev/hidraw` (found by report descriptor `0xFF60`, not a fixed
  number). Root-only by default: `setfacl` or the `packaging/` udev rule.
- **Windows / macOS** → `HidapiTransport` (the `hid` package).
- **WSL** → `WslBridgeTransport`: WSL has no USB-HID access, so it runs
  `_winbridge.py` under Windows `python.exe` and relays raw 64-byte packets over
  stdio. All logic (and file reads) stay in WSL; no path translation. Needs `hid`
  on **Windows** Python. **usbipd is deliberately not used** — it would detach the
  keyboard from Windows.

## Things that look like bugs but aren't

- **An ACK proves nothing is visible.** The firmware ACKs packets with the
  display off. To see output: brightness > 0 **and** the right mode (screen Custom
  `6`, keys Custom `253`). `device.py` sets the mode where it matters.
- **Config writes apply asynchronously**, and the read-back buffer (`0x14`) is
  only refreshed when a new session (`0x10`) is opened — a different buffer from
  where `0x15` writes. So a read right after a write can show the old value;
  `write_function_block` re-opens the session and settles before returning. Don't
  remove that.
- **`colorful` must be 1** for multi-colour effects; with 0 they render single-
  colour (often white).
- **Screen mode is forced to 0 when its brightness is 0** — you cannot hold a
  screen effect at zero brightness. Irrelevant visually (it's off either way).
- **Flash wear**: the screen *image* (`0x3B`) writes flash and persists — static
  images only. Screen animation (`0x3C`) and per-key writes (`0x23`) are volatile,
  no wear — animate freely.
- **Bluetooth does not work, full stop**: no vendor collection over BLE (ATK HUB
  requires a cable). Over BLE Windows even reports the device as `0000:0000`.

## Working rules

- **Never send the destructive opcodes.** `protocol.FORBIDDEN` blocks factory
  reset (`0x31`) and the bootloader range (`0xA0`–`0xC3`); keep it that way. Also
  never send out-of-range offsets (the firmware has OOB-write bugs on some
  handlers). Recovery if the screen locks up: factory reset `FN`+`ESC`+`Backspace`
  ~5 s.
- **Measure, don't estimate.** Any performance claim must come from a real
  measurement on hardware.
- **Every write is ACK-checked and stops at the first anomaly.** Don't add blind
  writes or work around the ACK check.
- **Detailed protocol / firmware / security notes live in the maintainer's
  Obsidian vault, not in this repo.** Don't add long design docs under `docs/`;
  keep code comments tight and put the deep notes in the vault.
- **No personal absolute paths** in committed files.
- **Captures go in as `.pcap`, not `.pcapng`** (a pcapng header embeds the host's
  CPU model and OS build).
- Commit/push only when asked.

## Legacy

`scripts/`, `hooks/` and `docs/` are the earlier Windows/WSL script toolkit, kept
for reference and being migrated onto this CLI. New work goes in `src/atk_yogo/`.
