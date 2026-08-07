# ATK Yogo 75 Pro — Custom Pixel Screen Animation Tool

Toolkit for loading custom animations onto the 6x6 pixel screen of the
ATK Yogo 75 Pro, given that ATK HUB only offers a handful of preset
animations and VIA is not supported on this model.

## Status: WORKING — verified on real hardware

Protocol reverse-engineered from a real Wireshark capture, verified byte by
byte (`send_image.py --selftest`) and **tested successfully on the actual
keyboard** (animations seen running on the screen).

| Component | Status | File |
|---|---|---|
| Send a custom static image over HID | ✅ **Working, tested on real hardware** | `scripts/send_image.py` |
| Play an animation (GIF) over HID | ✅ **Working** (host-side loop, see limitations) | `scripts/send_animation.py` |
| Short procedural animations for Claude Code hooks | ✅ **Working, seen on the real screen** | `scripts/atk_anim.py` |
| Non-blocking launch from Claude Code hooks | ✅ Working (tens of ms per hook) | `hooks/atk-hook.sh` |
| Coordination across several Claude sessions | ✅ Working, tested with 2 sessions | `.state/sessions/` |
| Image/GIF → raw pixel conversion (general use) | ✅ Working, tested | `scripts/image_to_frames.py` |
| HID device enumeration | ✅ Working | `scripts/find_device.py` |
| "Is the channel reachable?" diagnostic (USB vs BT) | ✅ Working, used for the Bluetooth verdict | `scripts/check_channel.py` |
| Wireshark capture → HID packet analysis | ✅ Working | `scripts/analyze_capture.py` |
| Console log parsing (IPC hook on ATK HUB) | ✅ Working | `scripts/parse_ipc_log.py` |

Confirmed data:
- ATK Vendor ID: **0x373B (14139)**, Yogo 75 Pro PID: **0x119B**
- Configuration channel: usagePage **0xFF60**, usage **0x61** (interface 1)
- Screen: **6x6** grid, **RGB888 row-major**, 108 bytes total
- Full HID protocol documented in `docs/00_plan.md`

## Known limitations

- **No firmware command for multi-frame animations** has been found yet:
  `send_animation.py` "animates" by resending each frame in sequence with
  the right timing, so the script has to stay running. Close it and the last
  frame sent stays on screen.
- **Mind the reset**: during development an attempt with a bug in the
  sequence counter locked the screen up (the keyboard and backlight kept
  working). Fixed with a **factory reset** (`FN+ESC+Backspace` held for 5
  seconds). The script now verifies an ACK for every packet and stops at the
  first anomaly, but if it ever locks up again, that is the remedy.
- Not validated yet: images with transparency, input sizes other than 6x6
  (they do get resized automatically).
- **Why nothing shows up even though you get ACKs**: the firmware accepts
  and acknowledges packets even when the screen doesn't draw them, so an ACK
  proves nothing visually. Two prerequisites, set in ATK HUB and **confirmed
  in practice** (with both fixed, all the animations became visible):
  (1) **screen brightness > 0**, (2) **LED matrix preset set to "Custom"** —
  in the other 12 presets the firmware draws its own animation and ignores
  the buffer we write.
- **USB only: it does NOT work over Bluetooth** (verified with
  `scripts/check_channel.py`, with the keyboard genuinely connected over BT
  and working as a keyboard). Direct comparison:

  | Transport | HID collections exposed | Vendor channel `0xFF60/0x61` |
  |---|---|---|
  | USB | 7 (including `0xFF60` and `0xFF00`) | ✅ present, ping ACKed |
  | Bluetooth | 5 (2× keyboard, mouse, system, consumer) | ❌ **absent** |

  Over BT the keyboard arrives through the standard BLE HID-over-GATT
  service (UUID `00001812-…`) and **exposes no vendor collection at all**:
  no `0xFF60`, not even the `0xFF00` that exists over USB. This is not a
  permissions or driver problem — that channel simply does not exist on that
  side, so the screen cannot be driven over Bluetooth. The hooks stay silent
  (without errors), by design.

  Note if you repeat the test: over BLE, Windows reports the device as
  `0000:0000`, not with ATK's VID `0x373B`. Filtering on VID alone concludes
  "keyboard not found" while it is in fact connected and typing —
  `check_channel.py` also matches on the product name.

  Confirmed by the vendor too: **ATK HUB itself requires a cable** and will
  not configure the keyboard over Bluetooth. So there isn't even a
  proprietary GATT service to reverse-engineer: that avenue is closed.

  You can still cycle the animation presets by hand with keyboard
  shortcuts, but **only by hand**: those combos are handled by the firmware,
  the host cannot send them.

  **The cost of that absence, brought to zero**: discovering the channel
  isn't there costs ~0.9 s of Python startup, and without a countermeasure
  that price would be paid on every single prompt for a whole Bluetooth
  session. So the player leaves a `.state/no-device` marker and the hook
  honours it for **60 s**, skipping the launch entirely. Verified on real
  BT: after the first attempt, **zero processes started**; once the minute
  is up it retries, so plugging the cable back in brings the animations back
  on its own.
- The channel sustains **~228 frames/s** (measured: 60 frames in 0.26 s), so
  the 20 fps used by the animations is comfortably below the limit.

## Usage

```bash
# static image
python3 scripts/send_image.py my_image.png --pid 0x119b

# animation (GIF), looping until you press Ctrl+C
python3 scripts/send_animation.py my_animation.gif --pid 0x119b

# play once
python3 scripts/send_animation.py my_animation.gif --pid 0x119b --once

# short procedural animation (the ones the hooks use)
python3 scripts/atk_anim.py think --duration 3
python3 scripts/atk_anim.py rainbow --duration 2   # "is it alive?" test
```

## Claude Code hooks

`hooks/atk-hook.sh <animation> [seconds] [repeats] [flags...]` fires an
animation in a fire-and-forget way: it starts detached (`setsid` plus
redirection of all three streams) and the script returns in tens of
milliseconds, so the session never slows down. The redirects matter: without
them Claude Code would keep waiting on the inherited pipes even after
`setsid`. If the keyboard is missing, asleep or on Bluetooth, the error is
swallowed and the exit status is still 0: a hook must never break the
session.

### Enabling and disabling them

They are declared in `~/.claude/settings.json`, under the `hooks` key.
**Adapt the path** to wherever you cloned the repo — that is the only path
to fix by hand, the script then resolves itself:

```json
{
  "hooks": {
    "SessionStart":     [{"hooks": [{"type": "command", "command": "bash /path/to/repo/hooks/atk-hook.sh rainbow 4"}]}],
    "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "bash /path/to/repo/hooks/atk-hook.sh reasoning 300 1 --register"}]}],
    "Stop":             [{"hooks": [{"type": "command", "command": "bash /path/to/repo/hooks/atk-hook.sh done 2 2 --unregister --resume-if-busy"}]}],
    "SessionEnd":       [{"hooks": [{"type": "command", "command": "bash /path/to/repo/hooks/atk-hook.sh unregister"}]}]
  }
}
```

They become active when Claude Code restarts, or after opening `/hooks`
once. To disable them, drop the `hooks` key: the scripts stay where they are
and keep working from the command line.

What each one does:

| Event | Command | Meaning |
|---|---|---|
| `SessionStart` | `rainbow 4` | session opened |
| `UserPromptSubmit` | `reasoning 300 1 --register` | orange ripple: thinking |
| `Stop` | `done 2 2 --unregister --resume-if-busy` | green checkmark: finished |
| `SessionEnd` | `unregister` | registry cleanup, no animation |

There are two levers for making an animation last longer, and they are not
interchangeable: **duration** suits the looping ones (`rainbow`,
`reasoning`), while the ones that tell a story and end (`done`) are better
**repeated** — stretching the checkmark only makes it look sluggish, drawing
it twice reads as a deliberate confirmation.

A note on timing: every launch carries ~1.2 s of fixed overhead before the
first frame appears (0.54 s of Python startup on Windows, plus importing
PIL/hid, opening the device and pinging). The duration you ask for is the
animation's, not the process's. Irrelevant for hooks, which are detached.

Available animations: `reasoning`, `think`, `done`, `error`, `run`,
`rainbow`.

`reasoning` is set to **300 s not because it lasts 300 s**, but because it
has to cover the whole turn: the ripple starts when you submit the prompt
and is preempted by `Stop`, which draws the checkmark. The 300 s is just a
safety ceiling in case `Stop` never arrives (session crash). Verified:
launched at 60 s and interrupted by `done`, the process exits immediately.

### Who owns the screen: the claim file

Hooks can fire in bursts, so `atk_anim.py` uses a **claim file**
(`%TEMP%/atk_yogo75_anim.claim`): every run claims ownership with a unique
token and bails out as soon as a newer run takes over. Without this the
animations would queue up and the screen would lag seconds behind what
Claude is actually doing. Only the run that still holds the claim blanks the
screen at the end, so an old animation finishing can't wipe the frame a new
one just drew.

Verified by launching three simultaneously: two exit with `preempted`, one
with `ok`, all with exit 0. The overlap lasts less than one frame (~50 ms)
and every frame rewrites all 108 bytes, so a torn frame corrects itself on
the next one. No risk of locking the screen up.

> **Measurement trap**: `python.exe` in WindowsApps is an alias that leaves
> a stub process as the parent of the real one, so **one** running animation
> shows up as **two** processes. Counting them naively makes it look like
> preemption is broken. Count processes by filtering on the command line,
> and remember the factor of 2.

### Several Claude sessions in parallel: the session registry

The claim file alone isn't enough with several sessions open, because it
can't tell which session an event came from. Without countermeasures this
happened:

- session B receiving a prompt preempts session A's ripple: A is still
  working but the screen tells B's story, and A's ripple never comes back;
- worst case, **A finishes, draws the checkmark and blanks the screen while
  B is still thinking** — black until B's next event, which if B is merely
  executing won't arrive until it's done.

The fix is a **registry of active sessions**: a `.state/sessions/` directory
holding one empty file per mid-turn session.

- `UserPromptSubmit` registers the session, `Stop` removes it.
- `Stop` blanks the screen **only if the registry is empty**. If someone
  else is still working, after the checkmark it **puts the ripple back**
  instead of leaving black, which would wrongly read as "nothing is
  running".
- `SessionEnd` clears the entry if the session closes mid-turn.

Two non-obvious details, both born from real problems:

1. **The registry lives in the repo, not in `%TEMP%`.** That way both
   Windows Python (through its own UNC path) and WSL bash see one set of
   files, and the `SessionEnd` hook can delete a file with `rm` without
   paying half a second of Python startup. The claim file stays in `%TEMP%`
   instead: it is read and written 20 times a second and wants fast local
   disk.
2. **Registering and unregistering happen in bash, not in the player.** The
   player starts ~1 s after the event; a very short turn could let `Stop`'s
   unregister land before the register did, leaving a phantom entry that
   kept the screen lit until the TTL expired. Doing it in bash keeps the two
   events in true order.

Against sessions that die without firing `Stop` there is a **900 s TTL**: a
registration only ever spans one turn, itself capped at 300 s by the hook,
so anything older is garbage by definition.

### Working out which event lit the screen

By the time you notice an animation, the hook that fired it is long gone, so
there is no way to work it out after the fact. Hence an optional trace:

```bash
touch .state/debug     # on
tail -f .state/hook.log
rm .state/debug        # off
```

Each line is `timestamp event animation session`. It is off by default and
when on it costs nothing measurable: it uses `$EPOCHSECONDS` rather than
`date(1)` precisely to avoid spawning a process.

One animation can start **without you typing anything**, and that is
intended: `Stop` with `--resume-if-busy` → `reasoning`, when **another
session** is still working, puts the ripple back instead of black at the end
of your turn. With a single session open it never happens.

### Brightness and battery

There are **two knobs in series**, and it helps to know which does what:

1. The screen brightness slider in **ATK HUB**: a master level the firmware
   applies on top of whatever values we send. At zero nothing is visible, no
   matter what we send (this was the very first stumbling block).
2. The player's **`--brightness 0.0-1.0`** flag: scales every RGB channel
   linearly before sending. It is not a perceptual curve, it is a real cut
   in LED current — at 0.25 the pixel `(255,115,0)` goes out as `(63,28,0)`.

```bash
python3 scripts/atk_anim.py rainbow --duration 3 --brightness 0.25
```

On **Bluetooth** power draw (over USB the question doesn't arise, it is bus
powered) there are two items:

- **LED current**, the dominant one. Some animations light all 36 pixels at
  full (`error`), others very few (`reasoning` keeps just 4 dim pixels
  between ripples). `--brightness` acts directly here.
- **Radio-awake time**: 20 fps × 2 packets = 40 reports per second for the
  whole turn, keeping the BLE link awake. `--fps 10` halves it and at 6x6
  the visual difference is minimal.

**What I don't know, and won't pretend to**: how many mAh it actually costs.
The keyboard exposes no battery property readable from Windows (verified:
`DEVPKEY_Bluetooth_*` does not include the level), so there is no way to
measure it from here. ATK HUB does show a battery percentage, though, so a
vendor command to read it **exists** and is capturable with the same method
that produced the screen protocol: that is the route if you ever want real
numbers instead of estimates.

### What it costs

All measured on the development machine, not estimated:

| What | Cost |
|---|---|
| Latency a hook adds to the session | **30–160 ms**, drops once warm (it is all Windows process spawn) |
| A hook while the keyboard is on Bluetooth | **~50 ms, no process started** (`no-device` marker) |
| `SessionEnd` hook latency (just an `rm`) | **0.00 s** (no Windows process) |
| Parsing `session_id` from stdin | **0.00 s** (bash builtins only) |
| CPU of the ripple while running, at 20 fps | **3.8% of one core** |
| RAM of the player process | **21.8 MB** |
| Delay before the first frame | ~1.2 s (0.54 s Python startup + PIL/hid imports + opening the device) |

To make it lighter still, the lever is `--fps` (at 10 fps the cost halves
and at 6x6 you barely notice).

**The hooks consume no tokens.** They are `command` hooks: Claude Code runs
a shell command and the model is not involved. Only `prompt` or `agent`
hooks would cost tokens, and we don't use those. On top of that these write
nothing to stdout and always exit 0, so nothing lands in the context: some
events (`UserPromptSubmit`) would inject a hook's output into the model's
context, and a non-zero exit would send stderr to the model. Silence plus
exit 0 avoids both.

## Requirements

The scripts must run on Windows (where the keyboard is attached), with
`pip install hidapi Pillow` on the **Windows** Python. From WSL the files are
reachable as `\\wsl.localhost\<DISTRO>\<repo-path>\...` — `wslpath -w "$PWD"`
prints the exact value.
