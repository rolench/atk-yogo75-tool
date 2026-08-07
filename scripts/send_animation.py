#!/usr/bin/env python3
"""Play a custom animation (GIF or folder of images) on the ATK Yogo 75 Pro
dot-matrix screen.

There's no confirmed firmware-side "store this multi-frame animation"
command yet (only the static single-image write protocol has been
reverse-engineered and verified against real hardware - see
docs/00_plan.md and send_image.py). So this plays the animation "live":
this script keeps running and repeatedly pushes the next frame to the
screen with the right delay, exactly like a slideshow. Close the script
(Ctrl+C) to stop; the screen keeps showing the last frame sent.

Usage:
    python3 send_animation.py animation.gif --pid 0x119b
    python3 send_animation.py animation.gif --pid 0x119b --once   # play once, don't loop
"""
import argparse
import sys
import time

from PIL import Image, ImageSequence

from send_image import AtkDotScreen, GRID_SIZE, PIXEL_BUFFER_SIZE


def frame_to_pixel_buffer(frame):
    im = frame.convert("RGB").resize((GRID_SIZE, GRID_SIZE), Image.NEAREST)
    px = im.load()
    buf = bytearray()
    for y in range(GRID_SIZE):
        for x in range(GRID_SIZE):
            buf.extend(px[x, y])
    assert len(buf) == PIXEL_BUFFER_SIZE
    return bytes(buf)


def load_animation(path):
    """Returns a list of (pixel_buffer, duration_seconds)."""
    im = Image.open(path)
    frames = []
    for frame in ImageSequence.Iterator(im):
        duration_ms = frame.info.get("duration", 100) or 100
        frames.append((frame_to_pixel_buffer(frame), duration_ms / 1000))
    if not frames:
        raise ValueError(f"Nessun frame trovato in {path}")
    return frames


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("animation", help="file GIF (animata o statica)")
    parser.add_argument("--vid", type=lambda x: int(x, 0), default=0x373B)
    parser.add_argument("--pid", type=lambda x: int(x, 0), required=True)
    parser.add_argument("--once", action="store_true", help="riproduci una sola volta invece di ripetere in loop")
    parser.add_argument("--fps-cap", type=float, default=10.0,
                         help="limite massimo di frame/sec da inviare via USB (default 10, per non saturare il canale)")
    args = parser.parse_args()

    frames = load_animation(args.animation)
    min_delay = 1.0 / args.fps_cap
    print(f"Caricati {len(frames)} frame da {args.animation}.")

    with AtkDotScreen(vid=args.vid, pid=args.pid) as screen:
        screen.send_ping()
        try:
            while True:
                for buf, duration in frames:
                    screen.send_pixel_buffer(buf)
                    time.sleep(max(duration, min_delay))
                if args.once:
                    break
        except KeyboardInterrupt:
            print("\nInterrotto (l'ultimo frame resta visibile sullo schermino).")


if __name__ == "__main__":
    main()
