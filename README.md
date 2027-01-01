# atk — ATK Yogo 75 Pro control CLI

Control the **ATK Yogo 75 Pro** keyboard from the command line, without the
ATK HUB app: the 6×6 dot-matrix screen (images and animations), the per-key RGB
backlight (presets *and* your own animations), device info, backup, and macros.

The vendor HID protocol was reverse-engineered (clean-room) from the ATK HUB v3
web bundle and confirmed by disassembling firmware 1.26. It is **verified on real
hardware** on Linux over USB.

## Status

| Area | State |
|---|---|
| `info`, `backup`, `devices` | ✅ tested on hardware |
| Screen: image / solid / clear / animate / get | ✅ tested on hardware |
| Backlight: get / set (mode, brightness, colour, speed) | ✅ tested on hardware |
| Per-key custom lighting + host-computed animations | ✅ tested on hardware |
| WSL (bridge) backend | ✅ tested on hardware |
| Windows (hidapi) backend | ✅ `info`, `devices`, `keys`, `screen get` tested on hardware |
| macOS (hidapi) backend | ⚙️ implemented, not tested |
| Macros (read/write, key binding) | 🚧 read works; write/binding not yet tested |

## How it connects

The keyboard exposes a vendor configuration channel on **USB interface 1**
(usagePage `0xFF60`, usage `0x61`). `atk` picks the right backend automatically:

| Platform | Backend | Extra dependency |
|---|---|---|
| **Linux** | `/dev/hidraw` (found by report descriptor) | none |
| **Windows / macOS** | hidapi | `hidapi` (not the `hid` package) |
| **WSL** | bridge: logic runs in WSL, raw packets relayed to a helper under Windows `python.exe` | `hidapi` on **Windows** Python |

> **Bluetooth is not supported**, and that is final: over BLE the keyboard exposes
> only the standard HID/Battery services — the vendor channel does not exist there
> (ATK HUB itself requires a cable). Connect by cable or the 2.4 GHz dongle.

## Install

```bash
# from the repo root
pip install .            # Linux
pip install .[hidapi]    # Windows / macOS (adds the hidapi backend)
```

On **Linux** the `/dev/hidraw` node is root-only by default. Grant access either
temporarily or permanently:

```bash
# temporary (cleared on replug)
sudo setfacl -m u:$USER:rw /dev/hidrawN

# permanent: install the bundled udev rule (grants the vendor interface only)
sudo install -m 0644 packaging/99-atk-yogo75.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
# then replug the keyboard
```

On **WSL**: run `pip install hidapi` in the **Windows** Python (not in WSL),
connect the keyboard to Windows, then use `atk` from WSL as usual — it starts the
Windows helper for you. `atk devices` checks the setup. If it says "Python was not
found", `python.exe` is only the Microsoft Store placeholder: install Python on
Windows, then reopen the WSL terminal so it picks up the new `PATH`.

## Usage

```bash
atk info                         # identity, capabilities, battery
atk backup --out backup.json     # dump every writable area

# screen (6x6)
atk screen solid '#00ff00'       # fill one colour (persistent)
atk screen image picture.png     # any image, downscaled to 6x6 (persistent)
atk screen animate loop.gif --fps 15   # stream a GIF (volatile, no flash wear)
atk screen get --out shot.png    # read back what's on the screen
atk screen clear

# backlight
atk backlight get
atk backlight set --brightness 60 --colorful 1        # e.g. a real rainbow
atk backlight set --mode 253 --color '#0066ff'        # 253 = per-key custom

# per-key (custom mode, as a pixel grid)
atk keys set --color '#00ff88'   # all keys one colour
atk keys set --key w --key a --key s --key d --color '#ff0000'   # only these keys
atk keys set --key esc --off     # turn one key off, keep the rest
atk keys set --off
atk keys get                     # live per-key colours
atk keys animate plasma          # host-computed animation (Ctrl-C to stop)
```

Output is JSON when piped (for scripts and agents) and a short human form on a
terminal. Exit codes: `0` ok, `1` device/communication error, `2` access/setup
needed, `3` invalid input.

### Per-key animations

Computed on the host per key (not firmware presets), so they are fully custom and
do not wear the flash (per-key writes update a volatile render buffer):

`plasma` · `ripple` · `sweep` · `rain` · `breathe` · `spiral`

```bash
atk keys animate ripple --fps 18 --brightness 80    # --seconds 0 = loop forever
```

The physical key map (84 LEDs, with each key's name, width and centre) lives in
`keylayout.py`; add effects there. An unknown `--key` name prints the full list.

## Good to know

- **An ACK does not mean anything is visible.** The firmware acknowledges packets
  even with the screen/backlight off. To see output you need **brightness > 0**
  and the right mode (screen: Custom / `6`; keys: Custom / `253`). `atk` sets the
  mode for you where it matters.
- **Flash vs streaming.** A screen *image* (`0x3B`) is written to flash and
  persists across power-off, but flash wears out — use it for static images only.
  Screen *animations* stream volatile frames (`0x3C`), and per-key writes (`0x23`)
  update a volatile buffer — both animate freely with no wear.
- **Writes apply asynchronously**, and the config read-back buffer is only
  refreshed on a new session, so a read immediately after a write can lag a beat;
  `atk` handles this internally.

## Safety

`atk` refuses to build the destructive opcodes: factory reset (`0x31`) and the
bootloader/flash range (`0xA0`–`0xC3`). Don't work around that. If the screen ever
locks up, a factory reset (`FN`+`ESC`+`Backspace` held ~5 s) recovers it.

## Development

```bash
uv run --with pytest --with click --with Pillow python -m pytest    # tests
uv run --with ruff ruff check src tests                             # lint
```

- Package layout: `src/atk_yogo/` — `protocol.py` (pure wire codec),
  `transport.py` (backends), `codec.py` (pixel encoders), `device.py`
  (high-level ops), `keylayout.py` (key map + effects), `cli.py`.
- Detailed protocol/firmware/security notes are kept in the maintainer's notes,
  not committed here; the code is the reference.
- The `scripts/`, `hooks/` and `docs/` trees are the earlier Windows/WSL toolkit,
  kept for reference and being migrated onto this CLI.

## Acknowledgements

Protocol derived clean-room from the ATK HUB v3 bundle and firmware 1.26. Thanks
to the prior community projects that mapped parts of this protocol, in particular
[lucasbilue/yogo](https://github.com/lucasbilue/yogo) and
[Wednesque/yogodot](https://github.com/Wednesque/yogodot).

## License

Apache-2.0 — see `LICENSE`. Not affiliated with ATK.
