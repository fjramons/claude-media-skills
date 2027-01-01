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

# rig_check: a leg that walks on the spot, the same leg with one defect of each kind, and no weights
cat > "$T/rig.py" <<'PY'
import sys
import bmesh
import bpy
from mathutils import Vector
out, kind = sys.argv[-2], sys.argv[-1]
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=1)
for v in bm.verts:
    v.co = (v.co.x * 0.2, v.co.y * 0.2, v.co.z + 0.5)
bmesh.ops.subdivide_edges(bm, edges=[e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) > 0.5], cuts=9)
me = bpy.data.meshes.new("pierna"); bm.to_mesh(me); bm.free()
leg = bpy.data.objects.new("pierna", me); scene.collection.objects.link(leg)
rig = bpy.data.objects.new("rig", bpy.data.armatures.new("rig")); scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
for name, low, high in (("cuerpo", 0.2, 1.0), ("pie", 0.0, 0.2)):
    b = rig.data.edit_bones.new(name); b.head, b.tail = (0, 0, low), (0, 0, high)
bpy.ops.object.mode_set(mode="OBJECT")
leg.modifiers.new("rig", "ARMATURE").object = rig
if kind != "unweighted":
    body, foot = leg.vertex_groups.new(name="cuerpo"), leg.vertex_groups.new(name="pie")
    for v in me.vertices:
        if not (kind == "bad" and v.co.z > 0.95):
            (foot if v.co.z < 0.25 else body).add([v.index], 1.0, "REPLACE")
    bone = rig.pose.bones["pie"]
    keys = {1: (0, 0), 5: (0.04, 0), 6: (0.04, 0.05), 9: (0, 0)}
    if kind == "bad":
        keys[3], keys[9] = (0.035, -0.02), (0.03, 0)
    for frame, (y, z) in sorted(keys.items()):
        bone.location = bone.bone.matrix_local.to_3x3().inverted() @ Vector((0, y, z))
        bone.keyframe_insert("location", frame=frame)
    for layer in rig.animation_data.action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for curve in bag.fcurves:
                    for k in curve.keyframe_points:
                        k.interpolation = "LINEAR"
bpy.ops.wm.save_as_mainfile(filepath=out)
PY
rig() { "$D/blender.sh" -b "$T/rig-$1.blend" --python "$D/rig_check.py" -- "${@:2}" 2>/dev/null; }
for k in good bad unweighted; do "$D/blender.sh" -b --factory-startup --python "$T/rig.py" -- "$T/rig-$k.blend" "$k" >/dev/null 2>&1 & done; wait
r=$(rig good --loop --feet pie); rc=$?
[[ $rc -eq 0 && $r == *'RESULT_OK {'* && $r == *'"loop_gap_mm": 0.0'* && $r == *'"slide_mm_per_frame": 0.0'* && $r == *'"ground_mm_per_frame": [0.0, 10.0]'* ]] \
  && echo "PASS blender.rig-check-good" || echo "FAIL blender.rig-check-good: rc=$rc $(tail -1 <<<"$r")"
r=$(rig bad --loop --feet pie); rc=$?
[[ $rc -eq 1 && $r == *'4 of 44 vertices have no weight"'* && $r == *'the loop jumps 30.0 mm between frames 1 and 9'* \
  && $r == *'pie: sinks 20.0 mm into the ground at frame 3'* && $r == *'pie: slides '* ]] \
  && echo "PASS blender.rig-check-finds-defects" || echo "FAIL blender.rig-check-finds-defects: rc=$rc $(tail -1 <<<"$r")"
r=$(rig unweighted); rc=$?
[[ $rc -eq 1 && $r == *'44 of 44 vertices have no weight (automatic weights failed'* ]] \
  && echo "PASS blender.rig-check-no-weights" || echo "FAIL blender.rig-check-no-weights: rc=$rc $(tail -1 <<<"$r")"
rig good --feet nope >/dev/null; rc=$?
[[ $rc -eq 2 ]] && echo "PASS blender.rig-check-usage-error" || echo "FAIL blender.rig-check-usage-error: rc=$rc"

# object_library: against a local copy of the four sites, with objects that must be refused; then import
cat > "$T/site.py" <<'PY'
import gzip
import hashlib
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
HF, DS = "/huggingface.co", "nvidia/simready-assets"
FUEL, ABO, PH = "/fuel.gazebosim.org/1.0/GoogleResearch/models", "/amazon-berkeley-objects.s3.amazonaws.com", "/api.polyhaven.com"
sha = lambda b: hashlib.sha256(b).hexdigest()
def tree(n, body=b"usd", size=None):
    f = lambda p, b, s=None: {"type": "file", "path": f"{n}/{p}", "size": s or len(b), "lfs": {"oid": sha(b)}}
    return [f(f"simready_usd/{n}.usd", body, size), f("simready_usd/Textures/a b.png", b"img"), f("simready_usd/source_assets/a b.png", b"img"),
            f(f"simready_usd/.thumbs/{n}.png", b"img"), f(".metadata/LICENSE.txt", b"img")]
TREES = {"mug_red_a01": tree("mug_red_a01"), "beerMug_big_a01": tree("beerMug_big_a01", size=300_000_000), "mug_bad_a01": tree("mug_bad_a01", b"USD"),
         "mug_out_a01": tree("mug_out_a01") + [{"type": "file", "path": "mug_out_a01/simready_usd/../../../x.usd", "size": 3}]}
OBJ = "mtllib model.mtl\n" + "".join(f"v {x} {y} {z}\n" for z in (5, 5.2) for y in (0, .1) for x in (0, .1)) + "usemtl m\nf 1 2 4 3\nf 5 6 8 7\nf 1 2 6 5\n"
GLTF = {"gltf": {"url": "https://dl.polyhaven.org/m.gltf", "size": 4, "md5": hashlib.md5(b"gltf").hexdigest(),
                 "include": {"textures/a.jpg": {"url": "https://dl.polyhaven.org/a.jpg", "size": 3, "md5": hashlib.md5(b"img").hexdigest()}}}}
product = {"3dmodel_id": "B01", "main_image_id": "i1", "product_type": [{"value": "SOFA"}], "item_name": [{"language_tag": "de_DE", "value": "Sofa blau"}, {"language_tag": "en_GB", "value": "Blue sofa"}]}
PAGES = {
    f"{PH}/assets": json.dumps({"mug_iron": {"name": "Iron Mug", "categories": ["dishes"], "tags": [], "dimensions": [100, 80, 90], "polycount": 7}}).encode(),
    f"{PH}/files/mug_iron": json.dumps({"gltf": {"1k": GLTF, "4k": GLTF}}).encode(), "/dl.polyhaven.org/m.gltf": b"gltf", "/dl.polyhaven.org/a.jpg": b"img",
    f"{ABO}/3dmodels/metadata/3dmodels.csv.gz": gzip.compress(b"3dmodel_id,path,faces,extent_x,extent_y,extent_z\nB01,1/B01.glb,9,2.0,0.8,0.9\n"),
    f"{ABO}/images/metadata/images.csv.gz": gzip.compress(b"image_id,height,width,path\ni1,1,1,aa/i1.jpg\n"),
    f"{ABO}/3dmodels/original/1/B01.glb": b"glb", f"{ABO}/images/small/aa/i1.jpg": b"img",
    f"{FUEL}/Mug_Blue/tip/files/meshes/model.obj": OBJ.encode(), f"{FUEL}/Mug_Blue/tip/files/meshes/model.mtl": b"newmtl m\nmap_Kd texture.png\n",
    f"{FUEL}/Mug_Blue/tip/files/materials/textures/texture.png": b"img"}
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_HEAD(self): self.do_GET()
    def do_GET(self):
        path, _, query = self.path.partition("?")
        extra, data = {}, PAGES.get(path)
        if path == f"{HF}/api/datasets/{DS}/tree/main":      # two pages
            names = [{"type": "directory", "path": n} for n in TREES]
            data = json.dumps(names[2:] if "cursor" in query else names[:2]).encode()
            if "cursor" not in query: extra["Link"] = f'<https:/{path}?cursor=2>; rel="next"'
        elif path.startswith(f"{HF}/api/"): data = json.dumps(TREES[path.rsplit("/", 1)[1]]).encode()
        elif path.startswith(f"{HF}/datasets/"): data = b"usd" if path.endswith(".usd") else b"img"
        elif path.startswith(f"{ABO}/listings/"): data = gzip.compress(json.dumps(product).encode() if path.endswith("_a.json.gz") else b"{}")
        elif path == FUEL:
            extra["X-Total-Count"] = "101"
            data = json.dumps([{"name": "Mug_Blue" if "page=2" in query else "Shoe", "filesize": 9, "license_name": "Creative Commons Attribution 4.0 International"}]).encode()
        self.send_response(200 if data is not None else 404)
        for k, v in {**extra, "Content-Length": str(len(data or b""))}.items(): self.send_header(k, v)
        self.end_headers()
        if self.command == "GET": self.wfile.write(data or b"")
s = ThreadingHTTPServer(("127.0.0.1", 0), H)
print(s.server_port, flush=True)
s.serve_forever()
PY
python3 -I "$T/site.py" > "$T/port" 2>/dev/null & site=$!
for _ in {1..300}; do [[ -s $T/port ]] && break; sleep 0.1; done  # macOS can take several seconds to resolve the name
ol() { NO_PROXY=127.0.0.1 XDG_CACHE_HOME="$T/cache" OBJECT_LIBRARY_TEST_SITE="http://127.0.0.1:$(cat "$T/port")" python3 -I "$D/object_library.py" "$@" 2>&1; }
r=$(ol search MUG); s=$(ol search blue sofa); ol search unicorn >/dev/null; rc=$?
[[ $r == *'{"polyhaven": 1, "simready": 4, "amazon": 0, "google": 1}'* && $r == *'polyhaven:mug_iron | Iron Mug | 10x8x9 cm | 7 faces'* \
  && $s == *'amazon:B01 | Blue sofa | 200x90x80 cm'* && $rc -eq 1 ]] && echo "PASS blender.objects-search" || echo "FAIL blender.objects-search: rc=$rc $r $s"
for i in simready:mug_red_a01 polyhaven:mug_iron amazon:B01 google:Mug_Blue; do ol get $i "$T/models" >/dev/null || echo "FAIL blender.objects-get: $i"; done
got=$(cd "$T/models" 2>/dev/null && find . -type f ! -name object.json ! -name CREDIT.txt | LC_ALL=C sort | tr '\n' ' ')
[[ $got == './B01/B01.glb ./Mug_Blue/model.mtl ./Mug_Blue/model.obj ./Mug_Blue/texture.png ./mug_iron/mug_iron.gltf ./mug_iron/textures/a.jpg ./mug_red_a01/.metadata/LICENSE.txt ./mug_red_a01/simready_usd/Textures/a b.png ./mug_red_a01/simready_usd/mug_red_a01.usd ' ]] \
  && echo "PASS blender.objects-get-only-what-is-needed" || echo "FAIL blender.objects-get-only-what-is-needed: $got"
n=$(ls -A "$T/models"); big=$(ol get simready:beerMug_big_a01 "$T/models"); bad=$(ol get simready:mug_bad_a01 "$T/models"); out=$(ol get simready:mug_out_a01 "$T/models")
again=$(ol get amazon:B01 "$T/models"); none=$(ol show google:Nope); ol show simready:../x >/dev/null; rc=$?
[[ $big == *'over the limit of 200 MB'* && $bad == *'arrived damaged'* && $out == *'unexpected path'* && $again == *'already exists'* && $none == *'use search'* \
  && $rc -eq 2 && $(ls -A "$T/models") == "$n" ]] && echo "PASS blender.objects-refusals" || echo "FAIL blender.objects-refusals: rc=$rc | $big | $bad | $out | $again | $none"
kill "$site" 2>/dev/null; wait "$site" 2>/dev/null
sed 's/"cm": null/"cm": [10, 10, 20]/' "$T/models/Mug_Blue/object.json" > "$T/object.json" && mv "$T/object.json" "$T/models/Mug_Blue/object.json"
r=$(PYTHONDONTWRITEBYTECODE=1 "$D/blender.sh" -b --factory-startup --python-expr "
import sys; sys.dont_write_bytecode = True; sys.path.insert(0, r'$D'); import bpy, import_object
bpy.ops.wm.read_factory_settings(use_empty=True)
h = import_object.load(r'$T/models/Mug_Blue'); o = h.children[0]
z = [(o.matrix_world @ v.co).z for v in o.data.vertices]
print('GOT', len(h.children), round(min(z), 3), round(max(z), 3))" 2>/dev/null)
[[ $r == *'GOT 1 0.0 0.2'* ]] && echo "PASS blender.objects-import" || echo "FAIL blender.objects-import: $(grep -E 'GOT|Error' <<<"$r")"
