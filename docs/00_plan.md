# ATK Yogo 75 Pro - Custom Pixel Screen Animation Tool

## Goal
Replace/extend ATK HUB in order to load custom animations onto the
keyboard's pixel screen, given that VIA is not supported by the firmware.

## Setup
- Keyboard connected over USB to a Windows PC.
- ATK HUB installed in `C:\Users\<YOUR-USER>\AppData\Local\Programs\ATK HUB`.
- Working session: WSL on the same PC.
- No USB capture done at the start: everything below was worked out from
  scratch.

## Plan
1. **Device identification**: the keyboard's VID/PID (Device Manager /
   `usbipd list` on Windows).
2. **Protocol capture**: Wireshark + USBPcap on Windows, capturing the HID
   traffic while ATK HUB is used to change/load an animation on the screen.
3. **Analysis**: move the capture into WSL (`/mnt/c/...`) and analyse it with
   `tshark`/scapy to isolate the HID reports (report ID, length, structure),
   telling control commands (e.g. "select animation slot", "begin upload")
   apart from data packets (the individual frames/pixels).
4. **Work out the image format**: screen resolution, colour depth
   (1bit/RGB/palette), byte order, any compression, and chunking if a frame
   exceeds the size of a single HID report.
5. **Python prototype**: a script using `hidapi`/`hid` to replay the commands
   and send an image/animation of our own.
6. **Final tool**:
   - image/GIF conversion -> the screen's native format
   - upload over USB HID
   - possibly multi-frame animations with custom timing

## Findings from static analysis of the public JS bundle

Source: `https://bpcdn.atkgear.com/hub-v3/production/3.2.14/static/index-C63sa-0R.js`
(minified/obfuscated bundle, but with some readable function names and
strings in the deobfuscation array).

- **ATK Vendor ID = 14139 (0x373B)**
- Vendor-specific configuration channel: **usagePage 0xFF60 (65376),
  usage 0x61 (97)**
- Generic HID framing library shared by all ATK products:
  - **64-byte** reports (`maxPayloadLength:64`)
  - `maxByteSize:20`, `timeout:100`ms, `retries:10`
  - frame mechanism with an index, ACK (`isAckFrame`) and checksum
    (`setChecksum`; error seen in the logs: "校验和错误: 期望..." =
    "checksum error: expected...")
  - functions: `splitFrame`, `extractFrameData`, `sendReport`
- Pixel-screen specific logic (names found, not yet decoded byte by byte):
  `getLcdProfile`, `getDynamicImageMetadata`, `getDynamicImageFrameSize`,
  `buildStaticImagePixelData`, `writeStaticImagePixelData`/
  `_writeStaticImagePixelData`, `writeDynamicImagePixelData`/
  `_writeDynamicImagePixelData`, `generateDynamicImageFileHeader`,
  `readStaticImagePixelData`, `readLcdDynamicImagePixelData`. They mention
  "CompressedGif" and "Uncompressed" formats.
- **Yogo 75 Pro screen resolution: 6x6 pixels** (from marketing/Kickstarter
  material).
- The **web** build (hub.atk.pro) in a normal browser cannot talk to the
  hardware: it uses a `HostServices` object which outside Electron is only a
  fallback ("HostServices not initialized, using fallback") — it needs the
  IPC bridge injected by the **desktop Electron** build (what the user
  already has installed as "ATK HUB"). Verified with a Playwright harness
  plus a mock of `navigator.hid` (`webhid-harness/explore.js`):
  `requestDevice`/`getDevices` are never called, the real flow goes through
  `deviceSelector.selectDevice()` on the HostServices object.
- **Conclusion**: the most direct way to get the exact bytes is to attach
  DevTools to the real Electron ATK HUB renderer via
  `--remote-debugging-port`, rather than capturing USB with Wireshark (see
  `03_electron_remote_debug.md`).

## CONFIRMED protocol (from a real Wireshark capture, verified byte by byte)

Capture: `captures/yogo_custom.pcap` — drawing a small red shape
(RGB 245,34,45) in ATK HUB's "Dot Matrix Screen Editor".
Automated verification: `python3 scripts/send_image.py --selftest` (PASSED).

- Screen: **6x6** grid, **row-major**, **3 bytes RGB888 per pixel**
  = **108 bytes total** for a complete static image.
- Every command is a **64-byte** HID output report:
  ```
  byte0:    0xaa                    magic
  byte1:    0x3b                    "write dot-matrix image chunk" command
  byte2:    offset (low byte)       offset into the 108-byte buffer (0 or 56 here)
  byte3:    offset (high byte)      0x00 at this image size
  byte4:    0x38 (56)               constant = chunk capacity, not the remaining length
  byte5:    sequence counter        increments per packet in the session (any increasing value works)
  byte6:    0x00                    reserved
  byte7:    0x00 request / 0x55 reply   ACK flag (the device mirrors the packet)
  byte8-63: 56 bytes of payload     pixel data for this chunk (last chunk zero-padded)
  ```
- 108 bytes > 56, so it takes **2 chunks** (offset 0 and offset 56).
- No explicit "commit" command was observed: every chunk written updates the
  screen immediately (ATK HUB shows a live preview while you draw).
- There is also a `0x10` ping/handshake command (all-zero payload) seen
  before the writes — probably a session keepalive, not strictly confirmed
  as required before writing.
- Not yet reverse-engineered: **multi-frame animation** (GIF) upload.
  Probably a different command (the function names found in the JS suggested
  a `writeDynamicImagePixelData` separate from the static one) — it would
  need a new, targeted capture to go beyond static images.

## Status
- [x] Vendor ID known (0x373B / 14139), usagePage/usage of the config channel known
- [x] Screen resolution known (6x6)
- [x] Generic HID framing structure understood (64B reports, retry/ACK/checksum)
- [x] **Exact commands to write a custom static image — verified byte by byte**
- [x] **Exact pixel format: RGB888 row-major, 108 bytes** — verified
- [x] **`scripts/send_image.py` — complete implementation, self-test passing**
- [x] Exact Yogo 75 Pro PID: **0x119B**
- [x] **Tested on real hardware** — animations seen on the screen
- [ ] Multi-frame animation (GIF) upload — still not reverse-engineered
