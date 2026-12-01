#!/usr/bin/env bash
# Unattended long-render launcher for Blender (template of the "blender" skill).
#
# Usage (arm it while the user is present; it is the only command that needs approval):
#   render_overnight.sh --detach SCRIPT.py OUT_DIR TOTAL_FRAMES
#       starts itself fully detached (survives the Claude session); log: OUT_DIR/render_overnight.log
#   render_overnight.sh SCRIPT.py OUT_DIR TOTAL_FRAMES
#       the same in the foreground (this is what --detach runs)
#
# It waits for OUT_DIR/GO. Its first line is "<engine> [samples] [extra flags...]", e.g.
# "cycles 1024" or "eevee 64 --threshold 0.01". Claude creates GO with the Write tool once review
# and calibration are done, so no Bash approval is needed in the middle of the night.
#
# Contract with the bpy script: it must accept
#   -- --rebuild --engine E [--samples N] --render   (resumable PNGs in OUT_DIR/frames/)
#   -- --encode                                      (builds the final MP4)
# Cycles device: exported as BLENDER_CYCLES_DEVICE = OPTIX (NVIDIA) | METAL (Apple Silicon) |
# NONE (CPU), from the GPU env_detect finds; override with BLENDER_CYCLES_DEVICE in media-config.
# Blender: the one env_detect finds (override BLENDER_BIN), resolved once at start.
# When done it writes "FIN" to the log: post-processes such as post_render.sh wait for that line.
#
# The whole body is a function, so bash parses the file completely before running it: replacing
# or updating the plugin while a render runs cannot break it.
set -u

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_DIR="$(cd "$SKILL_DIR/../.." && pwd)"
# shellcheck source=../../../scripts/lib/portable.sh
. "$PLUGIN_DIR/scripts/lib/portable.sh"
# shellcheck source=../../../scripts/lib/config.sh
. "$PLUGIN_DIR/scripts/lib/config.sh"

log() { echo "[$(date '+%F %T')] $*"; }
usage() { sed -n '2,8p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2; exit 2; }

cycles_device() {
  local forced gpu
  forced=$(cfg BLENDER_CYCLES_DEVICE)
  if [[ -n $forced ]]; then printf '%s\n' "$forced"; return; fi
  gpu=$("$PLUGIN_DIR/scripts/env_detect" 2>/dev/null | sed -n 's/.*"gpu": {"best": "\([a-z]*\)".*/\1/p' | head -n 1)
  case $gpu in
    nvidia) echo OPTIX ;;
    apple) echo METAL ;;
    *) echo NONE ;;
  esac
}

main() {
  if [[ ${1:-} == --detach ]]; then
    shift
    [[ $# -eq 3 ]] || usage
    local script out pid
    script=$(abspath "$1"); out=$(abspath "$2")
    [[ -f $script ]] || { echo "[render_overnight] ERROR: script not found: $script" >&2; exit 2; }
    mkdir -p "$out"
    pid=$(detach "$out/render_overnight.log" "$SKILL_DIR/scripts/render_overnight.sh" "$script" "$out" "$3")
    echo "RESULT_OK {\"pid\": $pid, \"log\": \"$out/render_overnight.log\", \"go\": \"$out/GO\"}"
    return 0
  fi
  [[ $# -eq 3 ]] || usage
  local SCRIPT OUT TOTAL GO ENGINE SAMPLES EXTRA_FLAGS i n
  SCRIPT=$(abspath "$1"); OUT=$(abspath "$2"); TOTAL=$3
  GO="$OUT/GO"

  local -a BLENDER=()
  read_lines BLENDER "$SKILL_DIR/scripts/blender.sh" --which
  if [[ ${#BLENDER[@]} -eq 0 ]]; then log "[render_overnight] ERROR: Blender not found"; exit 5; fi
  BLENDER_CYCLES_DEVICE=$(cycles_device)
  export BLENDER_CYCLES_DEVICE

  log "launcher armed (blender: ${BLENDER[*]}; cycles device: $BLENDER_CYCLES_DEVICE), waiting for $GO"
  while [ ! -f "$GO" ]; do sleep 30; done
  read -r ENGINE SAMPLES EXTRA_FLAGS < "$GO"
  ENGINE=${ENGINE:-eevee}
  log "GO received: engine=$ENGINE samples=${SAMPLES:-default} extra=${EXTRA_FLAGS:-}"

  local -a ARGS=(--rebuild --engine "$ENGINE")
  [ -n "${SAMPLES:-}" ] && ARGS+=(--samples "$SAMPLES")
  # shellcheck disable=SC2206  # extra flags are space-separated on purpose
  [ -n "${EXTRA_FLAGS:-}" ] && ARGS+=($EXTRA_FLAGS)

  # Up to 3 attempts: if Blender crashes, it resumes from the first missing PNG.
  for i in 1 2 3; do
    log "render attempt $i"
    "${BLENDER[@]}" -b --python "$SCRIPT" -- "${ARGS[@]}" --render
    n=$(find "$OUT/frames" -name '*.png' -size +0 2>/dev/null | wc -l | tr -d ' ')
    log "complete PNGs: $n / $TOTAL"
    [ "$n" -ge "$TOTAL" ] && break
  done

  log "final encode"
  "${BLENDER[@]}" -b --python "$SCRIPT" -- --encode
  log "FIN"
}

main "$@"; exit $?
