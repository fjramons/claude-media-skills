#!/usr/bin/env bash
# Post-process chained to render_overnight.sh (template of the "blender" skill).
#
# Usage:
#   post_render.sh --detach RENDER_LOG VIDEO.mp4 [COMMAND]
#       starts itself fully detached; log: <folder of VIDEO>/post_render.log
#   post_render.sh RENDER_LOG VIDEO.mp4 [COMMAND]      # foreground (what --detach runs)
#
# Waits until the launcher log ends in "] FIN", then runs COMMAND VIDEO.mp4.
# Default COMMAND: the plugin's optimize_video (long-term archive encode, HEVC, best encoder
# detected). COMMAND must be an executable path or a program on PATH; shell functions from the
# user's profile are not available in a detached process.
# If the launcher dies without writing FIN, nothing is done and the log says so.
set -u

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_DIR="$(cd "$SKILL_DIR/../.." && pwd)"
# shellcheck source=../../../scripts/lib/portable.sh
. "$PLUGIN_DIR/scripts/lib/portable.sh"

log() { echo "[$(date '+%F %T')] $*"; }
usage() { sed -n '2,8p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2; exit 2; }

resolve_cmd() {  # COMMAND -> absolute path, or empty if not runnable
  local c=$1
  if [[ $c == */* ]]; then [[ -x $c ]] && abspath "$c"; else command -v "$c" 2>/dev/null; fi
}

main() {
  local detached=0
  [[ ${1:-} == --detach ]] && { detached=1; shift; }
  [[ $# -ge 2 && $# -le 3 ]] || usage
  local LOG VIDEO CMD
  LOG=$(abspath "$1"); VIDEO=$(abspath "$2")
  CMD=$(resolve_cmd "${3:-$PLUGIN_DIR/scripts/optimize_video}")
  # Fail now, while the user is present, rather than at the end of the night.
  if [[ -z $CMD ]]; then
    echo "[post_render] ERROR: command not found or not executable: ${3:-$PLUGIN_DIR/scripts/optimize_video}" >&2
    exit 2
  fi

  if (( detached )); then
    local pid dir
    dir=$(dirname "$VIDEO"); mkdir -p "$dir"
    pid=$(detach "$dir/post_render.log" "$SKILL_DIR/scripts/post_render.sh" "$LOG" "$VIDEO" "$CMD")
    echo "RESULT_OK {\"pid\": $pid, \"log\": \"$dir/post_render.log\"}"
    return 0
  fi

  log "waiting for 'FIN' in $LOG"
  while ! grep -q '\] FIN$' "$LOG" 2>/dev/null; do
    if ! pgrep -f 'render_overnight\.sh' >/dev/null; then
      sleep 5
      grep -q '\] FIN$' "$LOG" 2>/dev/null && break
      log "render_overnight.sh ended without 'FIN'; no post-processing"
      exit 1
    fi
    sleep 60
  done

  if [ ! -s "$VIDEO" ]; then
    log "$VIDEO does not exist; no post-processing"
    exit 1
  fi

  log "$CMD $VIDEO"
  if "$CMD" "$VIDEO"; then
    log "POSTPROCESS_OK"
  else
    log "[post_render] ERROR: $CMD failed with code $?"
    exit 1
  fi
}

main "$@"; exit $?
