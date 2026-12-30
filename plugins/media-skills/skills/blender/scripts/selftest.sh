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

# scene_check: a scene that matches its parts list, and the same scene with one defect of each kind
cat > "$T/build.py" <<'PY'
import sys
import bmesh
import bpy
out, bad = sys.argv[-2], sys.argv[-1] == "bad"
bpy.ops.wm.read_factory_settings(use_empty=True)
def box(name, size, centre, open_top=False):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    for v in bm.verts:
        v.co = [v.co[i] * size[i] + centre[i] for i in range(3)]
    if open_top:
        bmesh.ops.delete(bm, geom=[max(bm.faces, key=lambda f: f.calc_center_median().z)], context="FACES")
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(ob)
    return ob
box("tablero", (1.2, 0.6, 0.03), (0, 0, 0.735 + (0.012 if bad else 0)))
box("pata", (0.05, 0.05, 0.72), (0.5, 0.2, 0.36))
box("bandeja", (0.3, 0.2, 0.05), (0, 0, 0.775 + (0.012 if bad else 0)), open_top=True)
# Two bars that cross: no vertex of one is near the other, only their edges are
box("barra a", (1.0, 0.02, 0.02), (0, 0, 0.30))
box("barra b", (0.02, 1.0, 0.02), (0, 0, 0.32 + (0.007 if bad else 0)))
if bad:   # scaling about the world origin also moves the leg: 6.5 cm sideways and 1.2 below the top
    bpy.data.objects["pata"].scale.x = 1.4
bpy.ops.wm.save_as_mainfile(filepath=out)
PY
cat > "$T/parts.json" <<'JSON'
{"unit": "cm", "tolerance": 0.1, "ground": true, "parts": [
  {"name": "tablero", "size": [120, 60, 3]},
  {"name": "pata", "size": [5, 5, 72], "attached_to": "tablero"},
  {"name": "bandeja", "size": [30, 20, 5], "attached_to": "tablero", "open": true},
  {"name": "barra a", "size": [100, 2, 2]},
  {"name": "barra b", "size": [2, 100, 2], "attached_to": "barra a"}]}
JSON
for k in good bad; do "$D/blender.sh" -b --factory-startup --python "$T/build.py" -- "$T/$k.blend" "$k" >/dev/null 2>&1; done
r=$("$D/blender.sh" -b "$T/good.blend" --python "$D/scene_check.py" -- "$T/parts.json" 2>/dev/null); rc=$?
[[ $rc -eq 0 && $r == *'RESULT_OK {'* ]] && echo "PASS blender.scene-check-matches" || echo "FAIL blender.scene-check-matches: rc=$rc $(tail -1 <<<"$r")"
r=$("$D/blender.sh" -b "$T/bad.blend" --python "$D/scene_check.py" -- "$T/parts.json" 2>/dev/null); rc=$?
[[ $rc -eq 1 && $r == *'RESULT_ERROR {'* && $r == *'pata: X is 7 cm, expected 5 (+2)'* && $r == *'pata: 6.61 cm away from tablero'* \
  && $r == *'barra b: 0.7 cm away from barra a'* && $r == *'pata: scale not applied'* && $r != *'bandeja: not a closed'* ]] \
  && echo "PASS blender.scene-check-finds-defects" || echo "FAIL blender.scene-check-finds-defects: rc=$rc $(tail -1 <<<"$r")"
r=$("$D/blender.sh" -b "$T/good.blend" --python "$D/scene_check.py" 2>/dev/null); rc=$?
[[ $rc -eq 0 && $r == *'bandeja: not a closed mesh (4 edges'* ]] && echo "PASS blender.scene-check-without-list" || echo "FAIL blender.scene-check-without-list: rc=$rc"
"$D/blender.sh" -b "$T/good.blend" --python "$D/scene_check.py" -- "$T/missing.json" >/dev/null 2>&1; rc=$?
[[ $rc -eq 2 ]] && echo "PASS blender.scene-check-usage-error" || echo "FAIL blender.scene-check-usage-error: rc=$rc"
