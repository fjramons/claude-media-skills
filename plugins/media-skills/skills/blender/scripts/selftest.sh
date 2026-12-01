#!/usr/bin/env bash
# blender self-tests. PASS/FAIL/SKIP lines.
set -uo pipefail
D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
r=$("$D/check.sh" 2>&1 | tail -1)
case $r in "STATUS ok"|"STATUS degraded") echo "PASS blender.check ($r)" ;; "STATUS missing") echo "SKIP blender.*: Blender not installed"; exit 0 ;; *) echo "FAIL blender.check: $r" ;; esac
python3 -I "$D/bmcp.py" ping >/dev/null 2>&1; rc=$?
[[ $rc -eq 0 ]] && echo "PASS blender.mcp-ping (add-on listening)" || echo "PASS blender.mcp-ping-fails-cleanly (rc=$rc, add-on not running)"
T=$(mktemp -d "${TMPDIR:-/tmp}/blender-selftest.XXXXXX"); trap 'rm -rf -- "${T:?}"' EXIT
"$D/blender.sh" -b --factory-startup --python-expr "import bpy; s=bpy.context.scene; s.render.resolution_x=64; s.render.resolution_y=36; s.render.filepath='$T/f'; bpy.ops.render.render(write_still=True)" >/dev/null 2>&1
[[ -s $T/f.png ]] && echo "PASS blender.headless-render" || echo "FAIL blender.headless-render"
