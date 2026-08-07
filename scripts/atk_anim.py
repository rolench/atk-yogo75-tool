#!/usr/bin/env python3
"""Play short procedural animations on the ATK Yogo 75 Pro 6x6 dot-matrix
screen, designed to be fired from Claude Code hooks.

Why procedural instead of GIF files: hooks fire constantly and want a
sub-second startup, and a 6x6 screen is far too small for a real GIF to
read as anything. Hand-drawn patterns at this resolution are legible; a
downscaled GIF is mush.

There is still no known firmware command to *store* a multi-frame
animation on the device (see docs/00_plan.md), so animations are played
host-side: this process pushes frame after frame and exits. That is fine
for a hook, which only ever wants a couple of seconds of feedback.

Two things make this safe to wire into hooks that can fire back-to-back:

- Takeover, not queueing. Every run claims ownership by writing a unique
  token to a claim file. Before each frame a run checks it still owns the
  claim, and bails out silently the moment a newer run takes over. Without
  this, a burst of hooks would queue up and the screen would lag seconds
  behind what Claude is actually doing.
- Ownership-checked restore. Only the run that still owns the claim gets
  to blank the screen at the end, so a finishing old animation can't wipe
  the frame a newer one just drew.
"""
import argparse
import math
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from send_image import AtkDotScreen, GRID_SIZE  # noqa: E402

N = GRID_SIZE  # 6

# Read and written once per frame (20x/s), so it lives on fast local disk.
CLAIM_FILE = Path(tempfile.gettempdir()) / "atk_yogo75_anim.claim"

# One file per Claude Code session that is currently mid-turn. Touched only
# a couple of times per turn, so unlike the claim file it can afford to live
# in the repo: that way Windows Python (which sees it through its UNC path)
# and WSL bash (which sees /home/...) agree on one set of files, and the
# SessionEnd hook can clean up with a plain `rm`, no Python startup at all.
SESSIONS_DIR = Path(__file__).resolve().parent.parent / ".state" / "sessions"

# A registration only ever spans one turn, which the hook itself caps at 300s.
# Anything older is a session that died without firing Stop; ignoring it stops
# one crashed session from keeping the screen lit forever.
SESSION_TTL_SECONDS = 900
RESUME_SECONDS = 300

# Written when the screen turns out to be unreachable — which is the normal
# state whenever the keyboard is on Bluetooth, since it exposes no vendor
# channel there. Finding that out costs ~0.9s of Python startup and HID
# enumeration, and without this marker that price would be paid on every
# single prompt for a whole Bluetooth session. The hook reads it and skips
# launching us at all; see the cooldown in atk-hook.sh.
NO_DEVICE_MARKER = SESSIONS_DIR.parent / "no-device"


# --------------------------------------------------------------------------
# Frame helpers. A "grid" is a list of N rows of N (r,g,b) tuples.
# --------------------------------------------------------------------------

BLACK = (0, 0, 0)


def blank_grid():
    return [[BLACK] * N for _ in range(N)]


def grid_to_buffer(grid, brightness=1.0):
    """Flatten a grid to the 108-byte RGB888 buffer the screen expects.

    `brightness` scales every channel linearly on the way out. It is a real
    cut in LED current, not a perceptual curve like scale() applies inside
    the animations — halving it genuinely halves what the LEDs draw, which
    is the point when running on battery over Bluetooth. It multiplies with
    the screen brightness set in ATK HUB, which acts as a master level on
    top of whatever values we send."""
    buf = bytearray()
    for row in grid:
        for r, g, b in row:
            buf.extend((min(255, int(r * brightness)),
                        min(255, int(g * brightness)),
                        min(255, int(b * brightness))))
    return bytes(buf)


def solid(color):
    return [[color] * N for _ in range(N)]


def scale(color, factor):
    """Dim a colour. The screen has no gamma correction we know of, so
    square the factor to make fades look linear to the eye."""
    f = max(0.0, min(1.0, factor)) ** 2
    return tuple(int(c * f) for c in color)


# --------------------------------------------------------------------------
# Animations. Each is a generator yielding (grid, frame_duration_seconds),
# and is expected to run roughly `duration` seconds in total.
# --------------------------------------------------------------------------

# The 16 border cells of a 6x6 grid, clockwise from top-left. Used by the
# spinner animations: a ring reads much better than anything else at 6x6.
RING = (
    [(0, c) for c in range(N)]
    + [(r, N - 1) for r in range(1, N)]
    + [(N - 1, c) for c in range(N - 2, -1, -1)]
    + [(r, 0) for r in range(N - 2, 0, -1)]
)

# Distance of each cell from the geometric centre of the grid. With an even
# side the centre falls between cells (2.5, 2.5), which is lucky: the 36
# cells land on exactly 6 distinct radii, so an expanding wavefront reads as
# a real circle rather than a square.
CENTER = (N - 1) / 2.0
DISTANCES = [[math.hypot(r - CENTER, c - CENTER) for c in range(N)] for r in range(N)]
MAX_DIST = max(max(row) for row in DISTANCES)


def anim_think(duration, color=(0, 90, 255), tail=6, fps=20):
    """A comet chasing around the border ring: 'working on it'."""
    step = 1.0 / fps
    for i in range(int(duration * fps)):
        grid = blank_grid()
        for t in range(tail):
            r, c = RING[(i - t) % len(RING)]
            grid[r][c] = scale(color, 1.0 - t / tail)
        yield grid, step


def anim_done(duration, color=(0, 255, 60), fps=20):
    """A checkmark drawn stroke by stroke, then a short fade-out."""
    check = [(3, 1), (4, 2), (3, 3), (2, 4), (1, 5)]
    draw_time = duration * 0.55
    step = draw_time / len(check)
    for i in range(1, len(check) + 1):
        grid = blank_grid()
        for r, c in check[:i]:
            grid[r][c] = color
        yield grid, step

    fade_frames = max(1, int(duration * 0.45 * fps))
    for i in range(fade_frames):
        grid = blank_grid()
        for r, c in check:
            grid[r][c] = scale(color, 1.0 - i / fade_frames)
        yield grid, 1.0 / fps


def anim_error(duration, color=(255, 0, 0), blinks=4):
    """Hard on/off blinking of a filled screen: impossible to miss."""
    step = duration / (blinks * 2)
    for _ in range(blinks):
        yield solid(color), step
        yield blank_grid(), step


def anim_reasoning(duration, color=(255, 115, 0), fps=20,
                   period=2.5, sweep=1.3, width=1.3, ember=0.22):
    """Orange ripple: a circular wave pushed out from the centre every
    `period` seconds, for as long as Claude is busy.

    Between waves the four centre cells keep a faint ember rather than going
    fully dark, so a glance at a screen in a gap still reads as 'working'
    instead of 'off'."""
    step = 1.0 / fps
    for i in range(int(duration * fps)):
        phase = (i * step) % period
        grid = blank_grid()
        for r in range(N):
            for c in range(N):
                d = DISTANCES[r][c]
                level = ember if d < 1.2 else 0.0
                if phase <= sweep:
                    # The front travels past MAX_DIST by a full width so the
                    # outermost corners get a complete pulse, not a clipped one.
                    front = (phase / sweep) * (MAX_DIST + width)
                    level = max(level, 1.0 - min(1.0, abs(d - front) / width))
                grid[r][c] = scale(color, level)
        yield grid, step


def anim_run(duration, color=(180, 0, 255), fps=20):
    """A bar sweeping top to bottom and back: 'running a command'."""
    step = 1.0 / fps
    frames = int(duration * fps)
    for i in range(frames):
        pos = i % (2 * N)
        row = pos if pos < N else (2 * N - 1 - pos)
        grid = blank_grid()
        for d in range(3):
            rr = row - d
            if 0 <= rr < N:
                grid[rr] = [scale(color, 1.0 - d / 3)] * N
        yield grid, step


def anim_rainbow(duration, fps=20):
    """Hue sweep across the diagonal. Mostly a 'is it alive' test pattern."""
    import colorsys

    step = 1.0 / fps
    for i in range(int(duration * fps)):
        grid = blank_grid()
        for r in range(N):
            for c in range(N):
                hue = ((r + c) / (2 * N - 2) + i / (fps * 2)) % 1.0
                grid[r][c] = tuple(int(v * 255) for v in colorsys.hsv_to_rgb(hue, 1, 1))
        yield grid, step


ANIMATIONS = {
    "think": anim_think,
    "reasoning": anim_reasoning,
    "done": anim_done,
    "error": anim_error,
    "run": anim_run,
    "rainbow": anim_rainbow,
}


# --------------------------------------------------------------------------
# Claim file: newest run wins, see module docstring.
# --------------------------------------------------------------------------

def claim():
    token = f"{os.getpid()}-{time.time_ns()}"
    CLAIM_FILE.write_text(token)
    return token


def still_owner(token):
    try:
        return CLAIM_FILE.read_text() == token
    except OSError:
        # Claim file vanished (temp cleanup, or nobody ever claimed): assume
        # we're alone rather than aborting a perfectly good animation.
        return True


# --------------------------------------------------------------------------
# Session registry: which Claude Code sessions are mid-turn right now.
#
# The screen is one shared resource but Claude Code sessions are many, and the
# claim file alone can't tell them apart: without this, session A finishing
# would blank the screen while session B is still working, and B's wave —
# already preempted — would never come back.
# --------------------------------------------------------------------------

def _safe_name(session_id):
    """Session ids come from hook JSON, so they must never be trusted as a
    path component."""
    return "".join(ch for ch in session_id if ch.isalnum() or ch in "-_")[:64]


def register_session(session_id):
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    (SESSIONS_DIR / session_id).write_text(str(time.time()))


def unregister_session(session_id):
    try:
        (SESSIONS_DIR / session_id).unlink()
    except OSError:
        pass


def busy_sessions(exclude=None):
    """Sessions still mid-turn, pruning any that died without firing Stop."""
    live = []
    now = time.time()
    try:
        entries = list(SESSIONS_DIR.iterdir())
    except OSError:
        return live
    for entry in entries:
        if entry.name == exclude:
            continue
        try:
            if now - entry.stat().st_mtime > SESSION_TTL_SECONDS:
                entry.unlink()
                continue
        except OSError:
            continue
        live.append(entry.name)
    return live


def _set_screen_reachable(reachable):
    """Leave a breadcrumb so the hook can stop launching us while the screen
    is out of reach. Cleared on success so plugging the cable back in brings
    the animations straight back."""
    try:
        if reachable:
            NO_DEVICE_MARKER.unlink()
        else:
            NO_DEVICE_MARKER.parent.mkdir(parents=True, exist_ok=True)
            NO_DEVICE_MARKER.write_text(str(int(time.time())))
    except OSError:
        pass


def play(name, duration, pid, vid, end_black=True, fps=20, repeat=1, brightness=1.0):
    """Play `name` for `duration` seconds, `repeat` times back to back.

    Repeating beats simply lengthening for animations that tell a story and
    end (the checkmark): stretching one just makes it sluggish, while
    playing it twice reads as a deliberate double confirmation. Lengthening
    is right for the looping ones (rainbow), where there is no story to
    replay."""
    token = claim()

    with AtkDotScreen(vid=vid, pid=pid) as screen:
        screen.send_ping()
        start = time.monotonic()
        for cycle in range(repeat):
            # Each cycle is paced against its own slice of wall clock rather
            # than by sleeping each frame's full step: an HID write costs
            # real time (2 chunks, each ACK-ed), so naive sleeping overshoots
            # badly, and the overshoot would compound across cycles.
            cycle_end = start + duration * (cycle + 1)
            for grid, step in ANIMATIONS[name](duration):
                if not still_owner(token):
                    return "preempted"
                screen.send_pixel_buffer(grid_to_buffer(grid, brightness))
                now = time.monotonic()
                if now >= cycle_end:
                    break
                time.sleep(min(step, cycle_end - now))

        if end_black and still_owner(token):
            screen.send_pixel_buffer(grid_to_buffer(blank_grid()))
    return "ok"


def main():
    parser = argparse.ArgumentParser(
        description="Play a short animation on the ATK Yogo 75 Pro dot-matrix screen.")
    parser.add_argument("animation", choices=sorted(ANIMATIONS), help="which animation to play")
    parser.add_argument("--duration", type=float, default=2.0,
                        help="seconds per play-through (default 2)")
    parser.add_argument("--repeat", type=int, default=1,
                        help="play it this many times back to back (default 1)")
    parser.add_argument("--vid", type=lambda x: int(x, 0), default=0x373B)
    parser.add_argument("--pid", type=lambda x: int(x, 0), default=0x119B)
    parser.add_argument("--fps", type=float, default=20.0)
    parser.add_argument("--brightness", type=float, default=1.0,
                        help="0.0-1.0 scale on every pixel; a real cut in LED current, "
                             "which is the main thing you can lower to save battery (default 1.0)")
    parser.add_argument("--hold", action="store_true",
                        help="leave the last frame on screen instead of blanking at the end")
    parser.add_argument("--quiet", action="store_true",
                        help="never fail loudly: for hooks, where a missing keyboard "
                             "(asleep, on Bluetooth, unplugged) must not break the session")
    parser.add_argument("--session", default=None,
                        help="id of the Claude Code session firing this animation")
    parser.add_argument("--register", action="store_true",
                        help="mark this session as mid-turn (fire with the 'working' animation)")
    parser.add_argument("--unregister", action="store_true",
                        help="mark this session as finished (fire with the 'done' animation)")
    parser.add_argument("--resume-if-busy", action="store_true",
                        help="if other sessions are still mid-turn, hand the screen back to "
                             "the working animation instead of blanking it")
    args = parser.parse_args()

    session = _safe_name(args.session) if args.session else None
    if session:
        if args.register:
            register_session(session)
        if args.unregister:
            unregister_session(session)

    # Checked before playing, because it decides whether this run is even
    # allowed to blank the screen when it finishes.
    # Requires a known session id: without one we can't tell our own entry
    # from someone else's, and would resume the wave for ourselves forever.
    others = busy_sessions(exclude=session) if (args.resume_if_busy and session) else []

    try:
        brightness = max(0.0, min(1.0, args.brightness))
        result = play(args.animation, args.duration, args.pid, args.vid,
                      end_black=not args.hold and not others, fps=args.fps,
                      repeat=max(1, args.repeat), brightness=brightness)
        if others and result == "ok":
            # Our session is done but someone else is still working, and their
            # wave was preempted by us. Put it back rather than leaving a black
            # screen that wrongly reads as 'nothing is running'.
            result = play("reasoning", RESUME_SECONDS, args.pid, args.vid,
                          end_black=True, fps=args.fps, brightness=brightness)
        _set_screen_reachable(True)
    except Exception as exc:
        _set_screen_reachable(False)
        if args.quiet:
            return 0
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if not args.quiet:
        print(f"{result} (other sessions still working: {len(others)})" if others else result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
