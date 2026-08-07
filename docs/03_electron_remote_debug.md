# Intercepting ATK HUB (Electron) via remote debugging

## Why this instead of Wireshark

Static analysis of the public JS bundle of hub.atk.pro (the web build of
ATK HUB) turned up the following:

- ATK Vendor ID = **14139 (0x373B)**, vendor-specific configuration channel
  on usagePage **0xFF60 (65376)**, usage **0x61 (97)**.
- There is a generic framing library shared by every ATK product, using
  **64-byte** HID reports, retries=10, timeout=100ms, with a frame index,
  an ACK mechanism and a checksum (names found in the code:
  `splitFrame`, `extractFrameData`, `isAckFrame`, `setChecksum`).
- The image-encoding logic (`getLcdProfile`, `buildStaticImagePixelData`,
  `writeDynamicImagePixelData`, `generateDynamicImageFileHeader`,
  `getDynamicImageFrameSize`) appears to live in the same JS bundle, shared
  between the web and desktop (Electron) builds.
- The pure web build (in a normal browser) **cannot talk to the hardware**:
  it goes through a `HostServices` object which, outside Electron, is just a
  fallback that refuses everything ("HostServices not initialized, using
  fallback"). The desktop build instead injects a real IPC bridge to the
  Electron main process, which does talk to the hardware.

So: **the very image-encoding logic we want to observe runs inside desktop
ATK HUB**, in its renderer process (essentially Chrome). Opening a DevTools
connection to that renderer lets us intercept the IPC/HID calls straight
from the real software, while it is used normally — no Wireshark, no
USBPcap.

## Steps

### 1. Locate the ATK HUB executable

Usually something like:
```
C:\Users\<YOUR-USER>\AppData\Local\Programs\ATK HUB\ATK HUB.exe
```
Check the exact `.exe` name in that folder.

### 2. Close ATK HUB completely

Check the system tray too and choose "Quit", not just closing the window.

### 3. Relaunch it with remote debugging enabled

In PowerShell (no administrator needed):
```
& "C:\Users\<YOUR-USER>\AppData\Local\Programs\ATK HUB\ATK HUB.exe" --remote-debugging-port=9222
```
The app should open normally, with no visible difference.

### 4. Check that debugging is live

Still in PowerShell:
```
curl http://localhost:9222/json/version
```
A JSON reply (e.g. containing `"Browser": "Chrome/..."`) means it works.

### 5. Check whether it is reachable from WSL

Depending on the WSL version and networking setup, WSL may not reach
Windows' `localhost:9222`. Test from inside WSL with the same command; if it
fails, use the Windows host IP instead, or drive the session from Windows
(see `04_console_hook_snippet.md`, which is what ended up being used).

### 6. Use the app normally while attached

Once attached to the renderer over CDP:
- Open the dot-matrix screen section in ATK HUB
- Switch animation / try editing something

Every observable HID/IPC call on the JS side gets logged meanwhile.

## Security note

`--remote-debugging-port` exposes a debug endpoint **without any
authentication** on the chosen port. That is acceptable for a local,
temporary reverse-engineering session, but don't leave it open longer than
needed: close the app and reopen it normally, without the flag, when done.
