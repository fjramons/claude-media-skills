#!/usr/bin/env bash
# Run the local Blender found by env_detect (Flatpak, native, snap, AppImage or Blender.app).
#
#   blender.sh ARGS...     # e.g. blender.sh -b --factory-startup --python-expr "import bpy; print(bpy.app.version_string)"
#   blender.sh --which     # print the command that would run, one word per line
#
# Override: BLENDER_BIN (environment or media-config) = path of a Blender binary.
# Errors start with "[blender] ERROR:". Exit 5 when Blender is not installed.
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_DIR="$(cd "$SKILL_DIR/../.." && pwd)"
# shellcheck source=../../../scripts/lib/portable.sh
. "$PLUGIN_DIR/scripts/lib/portable.sh"
# shellcheck source=../../../scripts/lib/config.sh
. "$PLUGIN_DIR/scripts/lib/config.sh"

json_field() { printf '%s' "$1" | sed -n "s/^{[^[]*\"$2\": \"\\([^\"]*\\)\".*/\\1/p" | head -n 1; }

# Prints the command, one word per line (Flatpak needs three words; paths may contain spaces).
blender_cmd() {
  local bin info kind path run
  bin=$(cfg BLENDER_BIN)
  if [[ -n $bin ]]; then printf '%s\n' "$bin"; return 0; fi
  info=$("$PLUGIN_DIR/scripts/env_detect" blender 2>/dev/null || echo '{"found": false}')
  [[ $info == *'"found": true'* ]] || return 5
  kind=$(json_field "$info" kind); path=$(json_field "$info" path); run=$(json_field "$info" run)
  case $kind in
    flatpak) printf '%s\n' flatpak run "$path" ;;
    *) printf '%s\n' "$run" ;;
  esac
}

if [[ ${1:-} == --which ]]; then
  blender_cmd || { echo "[blender] ERROR: Blender not found (run check.sh)" >&2; exit 5; }
  exit 0
fi

CMD=()
read_lines CMD blender_cmd
[[ ${#CMD[@]} -gt 0 ]] || { echo "[blender] ERROR: Blender not found (run check.sh)" >&2; exit 5; }
exec "${CMD[@]}" "$@"
