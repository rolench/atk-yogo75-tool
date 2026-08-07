# CLAUDE.md

Instructions for Claude Code working on this repo. `README.md` is the full
documentation (protocol, hooks, measurements); this file only carries what
you need in order to work here without breaking anything.

## What this is

A toolkit for driving the 6x6 dot-matrix screen on the ATK Yogo 75 Pro
keyboard, and animating it from Claude Code hooks. The HID protocol was
reverse-engineered from real Wireshark captures and is **confirmed on
hardware**; don't reinvent it, it is documented in `docs/00_plan.md`.

## The constraint that explains most of the architecture

The keyboard is a **Windows** device, but Claude Code runs in **WSL**, which
has neither USB passthrough nor a Bluetooth stack. Therefore:

- scripts that talk to the keyboard must run under `python.exe` (Windows
  Python), not WSL's `python3` — from WSL, pass the path converted with
  `wslpath -w`;
- `pip install hidapi Pillow` has to happen on the **Windows** Python.

```bash
python.exe scripts/check_channel.py          # is the channel reachable?
python.exe scripts/atk_anim.py rainbow --duration 3
cd scripts && python.exe send_image.py --selftest   # verifies the protocol, no hardware needed
```

## Things that look like bugs but aren't

- **An ACK does not prove anything is visible.** The firmware acknowledges
  packets even with the screen off. If "nothing shows up", check in ATK HUB:
  screen brightness > 0, and the LED matrix preset set to "Custom". In the
  other 12 presets the firmware ignores our buffer.
- **Bluetooth does not work, and that is final.** The keyboard exposes no
  vendor collection over BLE HID-over-GATT (ATK HUB itself confirms this by
  requiring a cable). The hooks stay silent on purpose.
- **One running animation = two `python.exe` processes.** The WindowsApps
  alias leaves a stub as the parent. Counting them naively makes it look
  like preemption is broken.
- **Over BLE, Windows reports the device as `0000:0000`**, not with ATK's
  VID `0x373B`. Filtering on VID alone concludes "keyboard not found" while
  it is happily typing.

## Working rules

- **Measure, don't estimate.** Every number in the README comes from a real
  measurement on this machine. If you add a performance claim, measure it.
- **Careful not to brick the screen.** A bug in the sequence counter once
  locked it up (fix: factory reset, `FN+ESC+Backspace` for 5 seconds).
  `send_image.py` verifies an ACK for every packet and stops at the first
  anomaly: do not work around that check.
- **Hooks must never break the session**: always detached, always `exit 0`,
  never anything on stdout (on some events it would land in the model's
  context, and a non-zero exit would send stderr to the model).
- **No personal absolute paths**: `hooks/atk-hook.sh` resolves itself
  relative to its own location. The only path to adapt is the one inside
  `~/.claude/settings.json`.
- **Captures go in as `.pcap`, not `.pcapng`**: a pcapng header embeds the
  capturing machine's CPU model and OS build.

## Diagnostics

`touch .state/debug` turns on hook tracing into `.state/hook.log`
(`timestamp event animation session`). It exists to answer "which event lit
the screen up?", since by the time you notice an animation the hook that
fired it is long gone.
