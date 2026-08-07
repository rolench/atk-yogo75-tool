#!/usr/bin/env bash
# Fire an animation on the ATK Yogo 75 Pro dot-matrix screen from a Claude
# Code hook.
#
#   atk-hook.sh <animation> [duration_seconds] [repeat] [extra player flags...]
#   atk-hook.sh unregister        # just drop this session from the registry
#
# The session id is read from the hook's JSON on stdin and passed through, so
# the player can tell sessions apart (see the registry notes in atk_anim.py).
# The `unregister` form is pure bash on purpose: SessionEnd only needs a file
# removed, and that shouldn't cost half a second of Python startup.
#
# Two constraints shape this script:
#
# 1. It must never slow the session down. Claude Code waits for a hook to
#    finish, so the animation is launched fully detached (setsid, all three
#    std streams redirected) and this script returns immediately. Without
#    the redirects Claude Code would keep waiting on the inherited pipes
#    even after setsid.
# 2. It must never break the session. The keyboard may be asleep, on
#    Bluetooth, or unplugged; Python may be missing. Everything is
#    swallowed and we always exit 0.
#
# The keyboard is a Windows USB device, so the player runs under Windows
# Python even though Claude Code runs in WSL — hence the UNC script path.

set -u

# Everything is resolved from where this script lives, so the repo can be
# cloned anywhere by anyone without editing paths.
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SESSIONS_DIR="$REPO/.state/sessions"

# Pull session_id out of the hook's JSON on stdin using only bash builtins.
# Doing this with cat+jq+tr+cut cost four extra process spawns and measured
# ~200ms per hook — paid on every prompt, before Claude even starts. Builtins
# bring it back under 60ms. The -t guard means a stdin that never closes
# can't hang the session; -d '' reads through to EOF.
PAYLOAD=""
IFS= read -r -d '' -t 0.5 PAYLOAD || true

SESSION=""
if [[ "$PAYLOAD" =~ \"session_id\"[[:space:]]*:[[:space:]]*\"([^\"]+)\" ]]; then
  SESSION="${BASH_REMATCH[1]}"
fi
# Never trust it as a path component: it is about to name a file.
SESSION="${SESSION//[^A-Za-z0-9_-]/}"
SESSION="${SESSION:0:64}"

# Opt-in trace: `touch .state/debug` to find out which event actually drove
# the screen, since by the time you notice an animation the hook that fired
# it is long gone. Uses $EPOCHSECONDS rather than date(1) to stay spawn-free.
if [ -f "$REPO/.state/debug" ]; then
  EVENT=""
  if [[ "$PAYLOAD" =~ \"hook_event_name\"[[:space:]]*:[[:space:]]*\"([^\"]+)\" ]]; then
    EVENT="${BASH_REMATCH[1]}"
  fi
  printf '%s %-18s %-12s %s\n' "${EPOCHSECONDS:-0}" "${EVENT:-?}" "${1:-?}" "${SESSION:-?}" \
      >> "$REPO/.state/hook.log" 2>/dev/null || true
fi

if [ "${1:-}" = "unregister" ]; then
  [ -n "$SESSION" ] && rm -f "$SESSIONS_DIR/$SESSION"
  exit 0
fi

ANIMATION="${1:-think}"; shift || true
DURATION="${1:-2}";      shift || true
REPEAT="${1:-1}";        shift || true

# Registry updates happen here, in bash, rather than inside the player.
# The player starts ~1s later (Python on Windows is slow to boot), and a very
# short turn could fire Stop's unregister before that register landed, leaving
# a phantom entry that keeps the screen lit until the TTL expires. Doing it
# synchronously in the hook keeps register/unregister in true event order.
PASSTHROUGH=()
for arg in "$@"; do
  case "$arg" in
    --register)
      [ -n "$SESSION" ] && mkdir -p "$SESSIONS_DIR" && : > "$SESSIONS_DIR/$SESSION"
      ;;
    --unregister)
      [ -n "$SESSION" ] && rm -f "$SESSIONS_DIR/$SESSION"
      ;;
    *)
      PASSTHROUGH+=("$arg")
      ;;
  esac
done

# Skip launching entirely while the screen is known to be unreachable — the
# normal state on Bluetooth, where the keyboard exposes no vendor channel.
# Discovering that costs ~0.9s of Python each time, so the player leaves a
# marker and we honour it for a cooldown. Short enough that plugging the
# cable back in restores the animations within a minute, with no manual step.
NO_DEVICE_COOLDOWN=60
MARKER="$REPO/.state/no-device"
if [ -f "$MARKER" ]; then
  MARKED=0
  read -r MARKED < "$MARKER" 2>/dev/null || MARKED=0
  if [[ "$MARKED" =~ ^[0-9]+$ ]] && \
     [ $(( ${EPOCHSECONDS:-0} - MARKED )) -lt "$NO_DEVICE_COOLDOWN" ]; then
    exit 0
  fi
fi

# The keyboard is a Windows device, so the player runs under Windows Python
# even though the hook runs in WSL. wslpath converts our Linux path into the
# \\wsl.localhost\... form Windows Python can open. Computed here, after the
# no-device cooldown, so the process spawn is skipped along with everything
# else when there is nothing to draw on.
if command -v python.exe >/dev/null 2>&1 && command -v wslpath >/dev/null 2>&1; then
  PLAYER="$(wslpath -w "$REPO/scripts/atk_anim.py" 2>/dev/null || true)"
fi

if [ -n "${PLAYER:-}" ]; then
  setsid python.exe "$PLAYER" "$ANIMATION" \
      --duration "$DURATION" --repeat "$REPEAT" --quiet \
      ${SESSION:+--session "$SESSION"} ${PASSTHROUGH+"${PASSTHROUGH[@]}"} \
      >/dev/null 2>&1 </dev/null &
  disown 2>/dev/null || true
fi

exit 0
