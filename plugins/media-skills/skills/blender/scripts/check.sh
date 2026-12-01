#!/usr/bin/env bash
# Status of the Blender environment for the "blender" skill.
#
#   check.sh             # Blender found/version, GPU render device, MCP add-on, ffmpeg, setup
#   check.sh --devices   # also start Blender headless and list the Cycles devices it really sees
#
# Last line: "STATUS ok|degraded|missing". Exit 0 ok, 1 degraded, 5 Blender missing.
# Degraded = Blender older than 5.0, or CPU-only rendering, unless the user accepted that
# limitation (ACCEPTED_LIMITATIONS_BLENDER contains "old-blender" / "no-gpu").
set -uo pipefail
export LC_ALL=C

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_DIR="$(cd "$SKILL_DIR/../.." && pwd)"
# shellcheck source=../../../scripts/lib/portable.sh
. "$PLUGIN_DIR/scripts/lib/portable.sh"
# shellcheck source=../../../scripts/lib/config.sh
. "$PLUGIN_DIR/scripts/lib/config.sh"

MIN_VERSION=5.0
limitation_accepted() { [[ ",$(cfg ACCEPTED_LIMITATIONS_BLENDER),"  == *",$1,"* ]]; }
json_field() { printf '%s' "$1" | sed -n "s/^{[^[]*\"$2\": \"\\([^\"]*\\)\".*/\\1/p" | head -n 1; }

st=ok
degrade() { [[ $st == ok ]] && st=degraded; return 0; }

echo "os: $(os_name) ($(uname -m 2>/dev/null))"

# --- Blender
info=$("$PLUGIN_DIR/scripts/env_detect" blender 2>/dev/null || echo '{"found": false}')
override=$(cfg BLENDER_BIN)
if [[ -n $override ]]; then
  if [[ -x $override ]]; then
    echo "blender: override BLENDER_BIN=$override"
    ver=$("$override" --version 2>/dev/null | grep -Eo '[0-9]+\.[0-9]+(\.[0-9]+)?' | head -n 1)
  else
    echo "blender: BLENDER_BIN=$override is not executable"; st=missing; ver=""
  fi
elif [[ $info == *'"found": true'* ]]; then
  ver=$(json_field "$info" version)
  echo "blender: ${ver:-unknown version} ($(json_field "$info" kind): $(json_field "$info" path))"
else
  echo "blender: NOT INSTALLED"; st=missing; ver=""
fi
if [[ $st != missing ]]; then
  major=${ver%%.*}
  if [[ -z $ver ]]; then
    echo "version: unknown (could not read it; $MIN_VERSION or newer expected)"
  elif [[ ${major:-0} =~ ^[0-9]+$ ]] && (( major < ${MIN_VERSION%%.*} )); then
    echo "version: TOO OLD ($MIN_VERSION or newer expected; the API notes in SKILL.md assume 5.x)"
    limitation_accepted old-blender || degrade
  else
    echo "version: ok (>= $MIN_VERSION)"
  fi
fi

# --- GPU -> Cycles device (the same rule render_overnight.sh uses)
full=$("$PLUGIN_DIR/scripts/env_detect" 2>/dev/null || true)
gpu=$(printf '%s' "$full" | sed -n 's/.*"gpu": {"best": "\([a-z]*\)".*/\1/p' | head -n 1)
forced=$(cfg BLENDER_CYCLES_DEVICE)
case ${gpu:-cpu} in
  nvidia) dev=OPTIX; echo "gpu: NVIDIA -> Cycles OPTIX (fallback CUDA), Eevee on the GPU" ;;
  apple)  dev=METAL; echo "gpu: Apple Silicon -> Cycles METAL, Eevee on the GPU" ;;
  *)      dev=NONE;  echo "gpu: no NVIDIA/Apple GPU detected -> Cycles on CPU (slow); Eevee uses whatever OpenGL/Vulkan GPU there is" ;;
esac
[[ -n $forced ]] && { dev=$forced; echo "cycles device: forced by BLENDER_CYCLES_DEVICE=$forced"; }
[[ $dev == NONE ]] && { limitation_accepted no-gpu || degrade; }

if [[ ${1:-} == --devices && $st != missing ]]; then
  "$SKILL_DIR/scripts/blender.sh" -b --factory-startup --python-expr '
import bpy
p = bpy.context.preferences.addons["cycles"].preferences
for t in ("OPTIX", "CUDA", "METAL", "HIP", "ONEAPI"):
    try:
        p.compute_device_type = t
    except TypeError:
        continue
    p.refresh_devices()
    names = [d.name for d in p.devices if d.type == t]
    if names:
        print("cycles devices:", t, "|", ", ".join(names))
' 2>/dev/null | grep '^cycles devices:' || echo "cycles devices: none (CPU only)"
fi

# --- MCP add-on (blender-mcp) socket
port=$(cfg BLENDER_MCP_PORT 9876)
if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
  echo "mcp add-on: listening on 127.0.0.1:$port (live route available)"
else
  echo "mcp add-on: not listening on 127.0.0.1:$port (live route off: in Blender press N > 'MCP for Blender' tab > Connect; headless still works)"
fi

# --- helpers used by the workflow
if have ffmpeg; then echo "ffmpeg: $(command -v ffmpeg)"; else echo "ffmpeg: not found (needed only for contact sheets and audio mixing)"; fi
if [[ -x $PLUGIN_DIR/scripts/optimize_video ]]; then echo "optimize_video: available (default post-process)"
else echo "optimize_video: not found (post_render.sh needs an explicit command)"; fi

echo "setup: $("$PLUGIN_DIR/scripts/media-config" setup-status blender)"
echo "STATUS $st"
case $st in ok) exit 0 ;; degraded) exit 1 ;; *) exit 5 ;; esac
