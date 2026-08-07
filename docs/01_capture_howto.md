# How to capture USB traffic on Windows

These steps must be done **on Windows** (not in WSL), because ATK HUB runs
there and native USB capture (USBPcap) has to run on the same side the
device is physically attached to.

## 1. Find the keyboard's VID/PID

- Open **Device Manager** → "Human Interface Devices" or "USB controllers".
- Look for a plausible entry ("USB Input Device", "HID-compliant vendor
  defined device", or something named ATK/Yogo).
- Right click → Properties → **Details** tab → **Hardware Ids** property.
  It reads something like `HID\VID_XXXX&PID_YYYY&...`. Note the VID and PID.

Alternatively, with Python on Windows, from PowerShell:
```
pip install pyusb
python -c "import usb.core; [print(d) for d in usb.core.find(find_all=True)]"
```

## 2. Install Wireshark + USBPcap

- Download Wireshark for Windows (official installer) and make sure
  **USBPcap** is ticked during installation.
- If Wireshark is already installed without USBPcap, re-run the installer
  and add it, or download USBPcap standalone.

## 3. Capture the traffic

1. Open Wireshark as administrator.
2. The interface list should show one or more `USBPcapN` entries (e.g.
   `USBPcap1`). With several USB hubs you may have to try a few to find the
   one the keyboard is attached to.
3. Start capturing on that interface BEFORE opening ATK HUB (or at least
   before performing the action you want to capture).
4. In ATK HUB:
   - Open the dot-matrix screen section.
   - Switch the selected animation (from one to another) — capture #1.
   - If possible, load or edit something custom even if limited (change a
     colour, an icon) — capture #2.
5. Stop the capture in Wireshark.
6. Filter to make the file more readable, e.g. in the filter field:
   `usb.transfer_type == 0x03` (interrupt transfer, typical for HID),
   or leave everything if you are unsure.
7. Save it, for example as:
   `C:\Users\<YOUR-USER>\Desktop\atk_capture_1.pcap`

   Prefer **pcap over pcapng**: a pcapng header embeds the CPU model and OS
   build of the machine that captured it, which you probably don't want to
   publish. `editcap -F pcap in.pcapng out.pcap` converts an existing one.

## 4. Move the file into WSL

From WSL, the Windows C: drive lives under `/mnt/c/...`, so:
```
cp /mnt/c/Users/<YOUR-USER>/Desktop/atk_capture_1.pcap <repo-path>/captures/
```

From there `scripts/analyze_capture.py` (or tshark directly) can read it.

## Tips for cleaner captures

- Keep captures short and targeted: start Wireshark, perform *a single
  action* (e.g. select animation B), stop immediately. The more surgical the
  capture, the easier it is to isolate the command you're after.
- Where possible, repeat the exact same action twice in separate captures:
  it helps tell the "fixed" bytes (protocol) from the ones that change
  (data, counters, checksums).
- Write down in plain words which action went into which capture (e.g.
  `atk_capture_switch_anim1_to_anim2.pcap`).
