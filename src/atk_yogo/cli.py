"""The ``atk`` command-line interface.

Output is JSON when stdout is not a terminal (for agents and scripts) and a
short human form on a terminal. Errors are JSON on stderr. Exit codes:
0 ok, 1 device/communication error, 2 access/setup needed, 3 invalid input.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import click

from atk_yogo import __version__, codec, keylayout
from atk_yogo.device import DEFAULT_KEY_BRIGHTNESS, AtkYogo
from atk_yogo.protocol import ProtocolError
from atk_yogo.transport import (
    NoDeviceError,
    PermissionErrorHint,
    TransportError,
    list_nodes,
    open_first,
)

CONTEXT_SETTINGS = {"help_option_names": ["-h", "--help"], "max_content_width": 100}
_state: dict[str, Any] = {"json": None, "debug": False}


def _use_json() -> bool:
    if _state["json"] is not None:
        return bool(_state["json"])
    return not sys.stdout.isatty()


def _emit(data: Any, human: str | None = None) -> None:
    if _use_json():
        click.echo(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        click.echo(human if human is not None else json.dumps(data, indent=2))


def _fail(msg: str, code: int) -> None:
    click.echo(json.dumps({"error": msg}, ensure_ascii=False), err=True)
    raise SystemExit(code)


@contextmanager
def _session() -> Iterator[AtkYogo]:
    """Open the device, translating failures to clean exit codes.

    Exit 2 for access/setup problems (permission denied, no device); exit 1 for
    communication errors once we are talking to it.
    """
    try:
        with AtkYogo(open_first()) as dev:
            yield dev
    except (PermissionErrorHint, NoDeviceError) as exc:
        _fail(str(exc), 2)
    except (ProtocolError, TransportError) as exc:
        _fail(str(exc), 1)


@click.group(context_settings=CONTEXT_SETTINGS)
@click.option("--json/--human", "as_json", default=None,
              help="Force JSON or human output. Default: JSON when piped.")
@click.option("--debug", is_flag=True, help="Show tracebacks for unexpected errors.")
@click.version_option(__version__, "-V", "--version", prog_name="atk")
def cli(as_json: bool | None, debug: bool) -> None:
    """Control the ATK Yogo 75 Pro from the command line (USB / 2.4 GHz dongle).

    \b
    Bluetooth cannot be controlled — the firmware does not expose the vendor
    channel over BLE. Connect by cable or dongle.

    \b
    Try:  atk info
          atk backup --out backup.json
          atk screen solid '#ff0055'
          atk screen image picture.png
          atk screen animate loop.gif --fps 15
          atk screen get --out shot.png
          atk keys animate plasma
          atk keys set --color '#00ff88'
          atk keys set --key esc --color '#ff0000'
          atk backlight get
    """
    _state["json"] = as_json
    _state["debug"] = debug


@cli.command()
def devices() -> None:
    """List the vendor HID nodes found (diagnostic)."""
    try:
        nodes = [{"path": n.path, "product": n.product} for n in list_nodes()]
    except TransportError as exc:
        _fail(str(exc), 2)
    _emit(nodes, human="\n".join(f"{n['path']}  {n['product']}" for n in nodes) or "(none)")


@cli.command()
def info() -> None:
    """Device identity, screen/backlight capabilities and battery."""
    with _session() as dev:
        data = {**vars(dev.info()), "battery": dev.battery()}
    bat = data["battery"]
    human = (
        f"ATK Yogo 75 Pro  fw {data['version']}  (AP v{data['protocol_version']})\n"
        f"screen: {data['dot_screen_rows']}x{data['dot_screen_cols']}, "
        f"{data['dot_screen_modes']} modes, max brightness {data['dot_screen_max_brightness']}\n"
        f"backlight: {data['key_light_modes']} modes, max brightness "
        f"{data['key_light_max_brightness']}\n"
        f"battery: {bat['percent']}%{' (charging)' if bat['charging'] else ''}"
    )
    _emit(data, human=human)


@cli.command()
@click.option("--out", type=click.Path(dir_okay=False, writable=True),
              help="Write the snapshot to this file instead of stdout.")
def backup(out: str | None) -> None:
    """Dump every writable area (config, macros) to a JSON snapshot."""
    with _session() as dev:
        snap = dev.backup()
    text = json.dumps(snap, ensure_ascii=False, indent=2)
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        _emit({"written": out}, human=f"backup written to {out}")
    else:
        click.echo(text)


@cli.group()
def screen() -> None:
    """Drive the 6x6 dot-matrix screen."""


@screen.command("image")
@click.argument("path", type=click.Path(exists=True, dir_okay=False))
def screen_image(path: str) -> None:
    """Show a persistent image (any file, downscaled to 6x6). Survives unplugging."""
    try:
        pixels = codec.image_to_pixels(path)
    except (OSError, ValueError) as exc:
        _fail(f"cannot read image: {exc}", 3)
    with _session() as dev:
        dev.show_image(pixels)
    _emit({"shown": path}, human=f"shown {path}")


@screen.command("solid")
@click.argument("color")
def screen_solid(color: str) -> None:
    """Fill the screen with one colour (e.g. '#ff0055')."""
    try:
        px = codec.solid(codec.parse_hex_color(color))
    except ValueError as exc:
        _fail(str(exc), 3)
    with _session() as dev:
        dev.show_image(px)
    _emit({"solid": color}, human=f"filled with {color}")


@screen.command("clear")
def screen_clear() -> None:
    """Turn the screen black (persistent)."""
    with _session() as dev:
        dev.show_image(codec.solid((0, 0, 0)))
    _emit({"cleared": True}, human="cleared")


@screen.command("animate")
@click.argument("path", type=click.Path(exists=True, dir_okay=False))
@click.option("--fps", default=15.0, show_default=True, help="Frames per second.")
@click.option("--loops", default=0, show_default=True, help="0 = loop until Ctrl-C.")
@click.option("--restore-firmware", is_flag=True,
              help="Hand the screen back to the firmware effect when stopping.")
def screen_animate(path: str, fps: float, loops: int, restore_firmware: bool) -> None:
    """Animate a GIF by streaming frames (volatile, no flash wear)."""
    try:
        frames = codec.gif_to_frames(path)
    except (OSError, ValueError) as exc:
        _fail(f"cannot read GIF: {exc}", 3)
    with _session() as dev:
        try:
            dev.stream_animation(frames, fps=fps, loops=loops,
                                 restore_firmware=restore_firmware)
        except KeyboardInterrupt:
            pass
    _emit({"animated": path, "frames": len(frames)}, human=f"done animating {path}")


@screen.command("get")
@click.option("--out", type=click.Path(dir_okay=False, writable=True),
              help="Save the image as a PNG (6x6, upscaled) instead of printing it.")
def screen_get(out: str | None) -> None:
    """Read back the image currently stored on the screen (0x3a)."""
    with _session() as dev:
        px = dev.read_screen_image()
    if out:
        codec.pixels_to_png(px, out)
        _emit({"written": out}, human=f"saved {out}")
    else:
        _emit({"pixels": px}, human=" ".join(f"{r:02x}{g:02x}{b:02x}" for r, g, b in px))


@cli.group()
def keys() -> None:
    """Control the per-key RGB backlight as a pixel grid (custom mode, no flash wear)."""


@keys.command("set")
@click.option("--key", "names", multiple=True, metavar="KEY",
              help="Only this key, e.g. esc, w, space, lshift. Repeat for more keys.")
@click.option("--color", help="Hex colour, e.g. '#00ff88' (default white).")
@click.option("--brightness", type=click.IntRange(1, 255),
              help="Default 80; with --key, the current level is kept.")
@click.option("--off", "turn_off", is_flag=True,
              help="Turn the backlight off; with --key, only those keys.")
def keys_set(names: tuple[str, ...], color: str | None, brightness: int | None,
             turn_off: bool) -> None:
    """Light every key, or only the given --key ones, in one colour.

    \b
    With --key the other keys keep their custom colour:
      atk keys set --key w --key a --key s --key d --color '#ff0000'
      atk keys set --key esc --off
    """
    rgb = (255, 255, 255)
    try:
        if color is not None:
            rgb = codec.parse_hex_color(color)
        indexes = [keylayout.key_index(n) for n in names]
    except ValueError as exc:
        _fail(str(exc), 3)
    if indexes:
        changed = [keylayout.KEY_NAMES[i] for i in indexes]
        shown = "off" if turn_off else color or "#ffffff"
        with _session() as dev:
            dev.update_key_colors(dict.fromkeys(indexes, (0, 0, 0) if turn_off else rgb),
                                  brightness=brightness)
        _emit({"keys": changed, "color": None if turn_off else shown},
              human=f"{', '.join(changed)}: {shown}")
        return
    with _session() as dev:
        if turn_off:
            dev.set_backlight(brightness=0)
            _emit({"off": True}, human="backlight off")
        else:
            dev.set_key_colors([rgb] * keylayout.NLED, set_mode=True,
                               brightness=brightness or DEFAULT_KEY_BRIGHTNESS)
            _emit({"color": color or "#ffffff"}, human=f"all keys {color or '#ffffff'}")


@keys.command("animate")
@click.argument("effect", required=False)
@click.option("--fps", default=18.0, show_default=True, help="Frames per second.")
@click.option("--seconds", default=0.0, show_default=True,
              help="Run for this long; 0 = loop until Ctrl-C.")
@click.option("--brightness", type=click.IntRange(1, 255), default=80, show_default=True)
def keys_animate(effect: str | None, fps: float, seconds: float, brightness: int) -> None:
    """Run a host-computed per-key animation.

    \b
    EFFECT is one of: plasma, ripple, sweep, rain, breathe, spiral.
    These are computed on the PC, not the firmware's presets.
    """
    if effect not in keylayout.EFFECTS:
        _fail(f"unknown effect {effect!r}; choose one of: "
              f"{', '.join(keylayout.EFFECTS)}", 3)
    fn = keylayout.EFFECTS[effect]

    def frame_fn(t: float) -> list[tuple[int, int, int]]:
        return fn(t, keylayout.LAYOUT)

    with _session() as dev:
        try:
            dev.animate_keys(frame_fn, fps=fps, seconds=seconds, brightness=brightness)
        except KeyboardInterrupt:
            pass
    _emit({"effect": effect, "seconds": seconds}, human=f"done: {effect}")


@keys.command("get")
def keys_get() -> None:
    """Read the live per-key colours the keyboard is showing (0x34)."""
    with _session() as dev:
        fb = dev.read_key_framebuffer()
    lit = sum(1 for p in fb if p != (0, 0, 0))
    _emit({"leds": fb, "count": len(fb), "lit": lit},
          human=f"{len(fb)} LEDs, {lit} lit; first 8: {fb[:8]}")


@cli.group()
def backlight() -> None:
    """Read and change the per-key RGB backlight."""


@backlight.command("get")
def backlight_get() -> None:
    """Show the current backlight settings."""
    with _session() as dev:
        data = dev.get_backlight()
    _emit(data, human=json.dumps(data))


@backlight.command("set")
@click.option("--mode", type=int, help="Effect mode (0=off … 20, 253=custom).")
@click.option("--brightness", type=click.IntRange(0, 255))
@click.option("--speed", type=int)
@click.option("--color", help="Hex colour, e.g. '#ff0055'.")
@click.option("--colorful", type=click.IntRange(0, 1))
def backlight_set(mode, brightness, speed, color, colorful) -> None:
    """Change backlight fields (read-modify-write; unset fields are left alone)."""
    rgb = None
    if color is not None:
        try:
            rgb = codec.parse_hex_color(color)
        except ValueError as exc:
            _fail(str(exc), 3)
    if all(v is None for v in (mode, brightness, speed, rgb, colorful)):
        _fail("nothing to set; pass at least one of --mode/--brightness/--speed/"
              "--color/--colorful", 3)
    with _session() as dev:
        dev.set_backlight(mode=mode, brightness=brightness, speed=speed,
                          color=rgb, colorful=colorful)
        data = dev.get_backlight()
    _emit(data, human=json.dumps(data))


def run(argv: list[str] | None = None) -> int:
    try:
        cli.main(args=argv, standalone_mode=False)
        return 0
    except SystemExit as exc:
        return int(exc.code or 0)
    except click.ClickException as exc:
        exc.show()
        return exc.exit_code
    except Exception as exc:
        if _state["debug"]:
            raise
        click.echo(json.dumps({"error": f"unexpected: {exc}"}, ensure_ascii=False), err=True)
        return 5


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(run())
