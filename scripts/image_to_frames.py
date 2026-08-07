#!/usr/bin/env python3
"""Convert an image or animated GIF into raw pixel-frame data for the
ATK Yogo 75 Pro screen.

We don't yet know the exact screen resolution / pixel format the firmware
expects (that comes out of the USB capture analysis). This tool is written
so those are just parameters: once `docs/00_plan.md` records the real
values, pass them here and get correctly-shaped raw frames ready to be
wrapped in whatever the USB protocol turns out to need.

Supported pixel formats:
    mono1     - 1 bit per pixel, packed MSB-first, row-major (on/off)
    gray4     - 4 bits per pixel grayscale (0-15), packed 2 pixels/byte
    rgb565    - 16 bit per pixel, big-endian
    rgb888    - 24 bit per pixel, R,G,B

Usage:
    python3 image_to_frames.py input.gif out_dir/ --width 64 --height 32 --format mono1
    python3 image_to_frames.py input.png out_dir/ --width 64 --height 32 --format rgb565
"""
import argparse
import os
import sys

from PIL import Image, ImageSequence


def to_mono1(frame):
    data = bytearray()
    w, h = frame.size
    row_bytes = (w + 7) // 8
    px = frame.load()
    for y in range(h):
        row = bytearray(row_bytes)
        for x in range(w):
            if px[x, y] > 127:
                row[x // 8] |= 0x80 >> (x % 8)
        data.extend(row)
    return bytes(data)


def to_gray4(frame):
    data = bytearray()
    w, h = frame.size
    px = frame.load()
    for y in range(h):
        row = bytearray((w + 1) // 2)
        for x in range(w):
            g = px[x, y] >> 4  # 0-15
            if x % 2 == 0:
                row[x // 2] = (g << 4)
            else:
                row[x // 2] |= g
        data.extend(row)
    return bytes(data)


def to_rgb565(frame):
    data = bytearray()
    w, h = frame.size
    px = frame.convert("RGB").load()
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            val = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
            data.append((val >> 8) & 0xFF)
            data.append(val & 0xFF)
    return bytes(data)


def to_rgb888(frame):
    data = bytearray()
    w, h = frame.size
    px = frame.convert("RGB").load()
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            data.extend((r, g, b))
    return bytes(data)


CONVERTERS = {
    "mono1": (to_mono1, "L"),
    "gray4": (to_gray4, "L"),
    "rgb565": (to_rgb565, "RGB"),
    "rgb888": (to_rgb888, "RGB"),
}


def prepare_frame(frame, size, mode):
    frame = frame.convert(mode).resize(size, Image.LANCZOS)
    return frame


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("input", help="image or animated GIF")
    parser.add_argument("outdir", help="directory where frame_XXXX.bin files are written")
    parser.add_argument("--width", type=int, required=True)
    parser.add_argument("--height", type=int, required=True)
    parser.add_argument("--format", choices=CONVERTERS.keys(), required=True)
    parser.add_argument("--max-frames", type=int, default=None)
    args = parser.parse_args()

    convert_fn, pil_mode = CONVERTERS[args.format]
    os.makedirs(args.outdir, exist_ok=True)

    im = Image.open(args.input)
    size = (args.width, args.height)

    count = 0
    durations = []
    for i, frame in enumerate(ImageSequence.Iterator(im)):
        if args.max_frames is not None and i >= args.max_frames:
            break
        prepped = prepare_frame(frame, size, pil_mode)
        raw = convert_fn(prepped)
        out_path = os.path.join(args.outdir, f"frame_{i:04d}.bin")
        with open(out_path, "wb") as f:
            f.write(raw)
        durations.append(frame.info.get("duration", 100))
        count += 1

    with open(os.path.join(args.outdir, "manifest.txt"), "w") as f:
        f.write(f"format={args.format}\n")
        f.write(f"width={args.width}\n")
        f.write(f"height={args.height}\n")
        f.write(f"frames={count}\n")
        f.write("durations_ms=" + ",".join(str(d) for d in durations) + "\n")

    print(f"Scritti {count} frame in {args.outdir} (formato {args.format}, {args.width}x{args.height})")


if __name__ == "__main__":
    main()
