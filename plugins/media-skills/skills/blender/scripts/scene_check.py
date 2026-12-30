"""Measure a Blender scene and compare it with a parts list, in numbers.

Run it with the skill's launcher (it only reads the scene, it never saves):

    blender.sh -b SCENE.blend --python scene_check.py -- [PARTS.json]

Without PARTS.json it reports every visible object (size, triangles, open edges, scale) and only
warns. With it, the scene must match the list:

    {"unit": "cm", "tolerance": 0.1, "ground": true, "max_triangles": 5000,
     "parts": [
       {"name": "top",  "size": [120, 60, 3]},
       {"name": "leg1", "size": [5, 5, 72], "attached_to": "top"},
       {"name": "lamp shade", "size": [20, 20, 15], "attached_to": "lamp arm", "open": true}]}

- unit: m, cm or mm (default m), used for every number in the file and in the output.
- name: an object, a parent whose children form the part, or a collection.
- size: X, Y, Z of the world bounding box; null skips an axis. "space": "local" measures along the
  object's own axes, for a part that is rotated (single objects only).
- attached_to: part (or list of parts) it must touch. The gap may not exceed the tolerance.
- open: true accepts a mesh that is not closed (a sheet, a lamp shade).
- ground: true requires the lowest point of the parts to be at Z = 0.

Last line: RESULT_OK {json} or RESULT_ERROR {json}. Exit: 0 ok, 1 the scene does not match,
2 usage error. Geometry Nodes instances are not measured unless they are realized.
"""
import json
import os
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

GEOMETRY = {"MESH", "CURVE", "SURFACE", "FONT", "META"}
PER_METRE = {"m": 1.0, "cm": 100.0, "mm": 1000.0}
MAX_SAMPLES = 20000


def finish(ok, code, **data):
    print(("RESULT_OK " if ok else "RESULT_ERROR ") + json.dumps(data, ensure_ascii=False), flush=True)
    sys.stdout.flush()
    os._exit(code)      # Blender would otherwise turn the code into its own


def usage(message):
    print(f"[scene_check] ERROR: {message}", file=sys.stderr)
    finish(False, 2, error=message)


class Shape:
    """World-space triangles of one or more evaluated objects."""

    def __init__(self, objects, depsgraph, local=False):
        self.verts, self.tris, self.edges = [], [], []
        self.open_edges = self.loose = 0
        for obj in objects:
            evaluated = obj.evaluated_get(depsgraph)
            mesh = evaluated.to_mesh()
            if mesh is None:
                continue
            if local:
                scale = obj.matrix_world.to_scale()
                points = [Vector(a * b for a, b in zip(v.co, scale)) for v in mesh.vertices]
            else:
                points = [obj.matrix_world @ v.co for v in mesh.vertices]
            base = len(self.verts)
            self.verts += points
            mesh.calc_loop_triangles()
            self.tris += [tuple(base + i for i in t.vertices) for t in mesh.loop_triangles]
            self.edges += [tuple(base + i for i in e.vertices) for e in mesh.edges]
            faces, used = {}, set()
            for p in mesh.polygons:
                used.update(p.vertices)
                for key in p.edge_keys:
                    faces[key] = faces.get(key, 0) + 1
            self.open_edges += sum(1 for n in faces.values() if n != 2)
            self.loose += len(mesh.vertices) - len(used)
            evaluated.to_mesh_clear()

    def bounds(self):
        axes = list(zip(*self.verts))
        return [min(a) for a in axes], [max(a) for a in axes]

    def tree(self):
        return BVHTree.FromPolygons(self.verts, self.tris)


def inside(point, tree):
    """Ray parity along a skewed direction, so that it does not run along faces or edges."""
    direction, hits, origin = Vector((0.5773, 0.2113, 0.7887)).normalized(), 0, point.copy()
    while hits < 1000:
        location, _, _, _ = tree.ray_cast(origin, direction)
        if location is None:
            break
        hits += 1
        origin = location + direction * 1e-5
    return hits % 2 == 1


def nearest(point, tree):
    distance = tree.find_nearest(point)[3]
    return float("inf") if distance is None else distance


def edge_distance(shape, tree):
    """Smallest distance from the edges of a shape to a surface. The minimum between two meshes is
    always on an edge or vertex of one of them, so both directions together give the gap."""
    per_edge = max(2, min(24, MAX_SAMPLES // max(1, len(shape.edges))))
    best = []
    for a, b in shape.edges:
        a, b = shape.verts[a], shape.verts[b]
        for i in range(per_edge + 1):
            best.append((nearest(a.lerp(b, i / per_edge), tree), i / per_edge, a, b))
    best.sort(key=lambda s: s[0])
    result = best[0][0] if best else float("inf")
    for _, t, a, b in best[:12]:                       # refine around the closest samples
        low, high = max(0.0, t - 1 / per_edge), min(1.0, t + 1 / per_edge)
        for _ in range(30):
            m1, m2 = low + (high - low) / 3, high - (high - low) / 3
            if nearest(a.lerp(b, m1), tree) < nearest(a.lerp(b, m2), tree):
                high = m2
            else:
                low = m1
        result = min(result, nearest(a.lerp(b, (low + high) / 2), tree))
    return result


def gap(one, two):
    t1, t2 = one.tree(), two.tree()
    if t1.overlap(t2) or inside(one.verts[0], t2) or inside(two.verts[0], t1):
        return 0.0
    return min(edge_distance(one, t2), edge_distance(two, t1))


def objects_of(name):
    obj = bpy.context.scene.objects.get(name)
    if obj:
        if obj.type in GEOMETRY:
            return [obj]
        return [o for o in obj.children_recursive if o.type in GEOMETRY]
    collection = bpy.data.collections.get(name)
    return [o for o in collection.all_objects if o.type in GEOMETRY] if collection else []


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            spec = json.load(f)
    except (OSError, ValueError) as e:
        usage(f"cannot read {path}: {e}")
    if not isinstance(spec, dict) or not isinstance(spec.get("parts"), list) or not spec["parts"]:
        usage("the parts file needs a non-empty \"parts\" list")
    if spec.get("unit", "m") not in PER_METRE:
        usage("unit must be m, cm or mm")
    names = [p.get("name") if isinstance(p, dict) else None for p in spec["parts"]]
    if None in names or len(set(names)) != len(names):
        usage("every part needs its own \"name\"")
    for p in spec["parts"]:
        if p.get("size") is not None and len(p["size"]) != 3:
            usage(f"size of {p['name']} must be [x, y, z]")
        parents = p.get("attached_to") or []
        p["attached_to"] = [parents] if isinstance(parents, str) else parents
        for parent in p["attached_to"]:
            if parent not in names:
                usage(f"{p['name']} is attached to {parent}, which is not in the list")
    return spec


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(args) > 1:
        usage("expected at most one argument: PARTS.json")
    spec = load(args[0]) if args else None
    unit = spec.get("unit", "m") if spec else "m"
    # One Blender unit is scale_length metres
    factor = (bpy.context.scene.unit_settings.scale_length or 1.0) * PER_METRE[unit]
    tolerance = float(spec.get("tolerance", 0.001 * PER_METRE[unit])) if spec else 0.0
    depsgraph = bpy.context.evaluated_depsgraph_get()
    if spec:
        parts = spec["parts"]
    else:
        parts = [{"name": o.name, "attached_to": []} for o in bpy.context.scene.objects
                 if o.type in GEOMETRY and o.visible_get()]

    errors, warnings, report, shapes = [], [], [], {}
    for part in parts:
        name, objects = part["name"], objects_of(part["name"])
        shape = Shape(objects, depsgraph)
        if not shape.tris:
            (errors if spec else warnings).append(f"{name}: not found, or it has no faces")
            continue
        shapes[name] = shape
        if part.get("space") == "local":
            if len(objects) != 1:
                usage(f"{name}: space local needs a single object")
            low, high = Shape(objects, depsgraph, local=True).bounds()
        else:
            low, high = shape.bounds()
        size = [(b - a) * factor for a, b in zip(low, high)]
        entry = {"name": name, "size": [round(s, 4) for s in size], "triangles": len(shape.tris)}
        for axis, have, want in zip("XYZ", size, part.get("size") or [None] * 3):
            if want is not None and abs(have - want) > tolerance + 1e-6 * max(1.0, abs(want)):
                errors.append(f"{name}: {axis} is {have:.4g} {unit}, expected {want:g} ({have - want:+.4g})")
        if shape.open_edges:
            entry["open_edges"] = shape.open_edges
            if not part.get("open"):
                (errors if spec else warnings).append(
                    f"{name}: not a closed mesh ({shape.open_edges} edges without exactly 2 faces)")
        if shape.loose:
            warnings.append(f"{name}: {shape.loose} loose vertices")
        for o in objects:
            if any(abs(s - 1) > 1e-4 for s in o.scale):
                warnings.append(f"{o.name}: scale not applied ({', '.join(f'{s:.4g}' for s in o.scale)})")
        report.append(entry)

    entries = {e["name"]: e for e in report}
    for part in parts:
        for parent in part["attached_to"]:
            if part["name"] in shapes and parent in shapes:
                distance = gap(shapes[part["name"]], shapes[parent]) * factor
                entries[part["name"]].setdefault("gaps", {})[parent] = round(distance, 4)
                if distance > tolerance + 1e-6:
                    errors.append(f"{part['name']}: {distance:.4g} {unit} away from {parent}")

    lowest = min((s.bounds()[0][2] for s in shapes.values()), default=0.0) * factor
    triangles = sum(e["triangles"] for e in report)
    if spec and spec.get("ground") and shapes and abs(lowest) > tolerance + 1e-6:
        errors.append(f"lowest point at Z = {lowest:.4g} {unit}, expected 0")
    if spec and spec.get("max_triangles") and triangles > spec["max_triangles"]:
        errors.append(f"{triangles} triangles, budget {spec['max_triangles']}")

    finish(not errors, 1 if errors else 0, unit=unit, tolerance=tolerance, triangles=triangles,
           lowest_z=round(lowest, 4), parts=report, errors=errors, warnings=warnings)


try:
    main()
except Exception as e:  # noqa: BLE001 - always end with a RESULT line
    finish(False, 1, error=f"{type(e).__name__}: {e}")
