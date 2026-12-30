"""Check a rigged (and optionally animated) character, in numbers.

Run it with the skill's launcher (it only reads the scene, it never saves):

    blender.sh -b SCENE.blend --python rig_check.py -- [--loop] [--feet BONE,BONE] [--tolerance MM]

It looks at every visible mesh with an Armature modifier:

- weights: vertices without weight on a deforming bone (error), more than 4 bones per vertex, and
  meshes with open or microscopic edges, the usual reasons why automatic weights fail.
- movement, over the scene's frame range: the frame where the mesh crosses itself most, where its
  edges stretch most, and how much the volume changes, all compared with the rest pose. IK targets
  out of reach are reported too.
- --loop: the first and last keyed pose of the action must be the same (render one frame less).
- --feet: bones that stand on the ground at Z = 0. Their soles may not sink, and while a foot is
  down it must move with the ground: still if the character travels, at constant speed if it walks
  on the spot.
- --tolerance: for loop, feet and IK, in mm. Default: 0.5 % of the character's height.

Last line: RESULT_OK {json} or RESULT_ERROR {json}. Exit: 0 ok, 1 something is wrong, 2 usage error.
Crossings and stretch are only warnings: some are normal at armpits and groins, so look at that frame.
"""
import argparse
import json
import os
import statistics
import sys

import bpy
from mathutils.bvhtree import BVHTree

MAX_FRAMES = 60         # crossings are slow: longer ranges are sampled
TINY = 1e-4             # edge length / character height below which automatic weights may fail


def finish(ok, code, **data):
    print(("RESULT_OK " if ok else "RESULT_ERROR ") + json.dumps(data, ensure_ascii=False), flush=True)
    sys.stdout.flush()
    os._exit(code)      # Blender would otherwise turn the code into its own


def usage(message):
    print(f"[rig_check] ERROR: {message}", file=sys.stderr)
    finish(False, 2, error=message)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        usage(message)


def evaluated(obj):
    """World-space vertices, faces and edges of the mesh as it is now."""
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = ev.to_mesh()
    points = [obj.matrix_world @ v.co for v in mesh.vertices]
    faces = [tuple(p.vertices) for p in mesh.polygons]
    edges = [tuple(e.vertices) for e in mesh.edges]
    ev.to_mesh_clear()
    return points, faces, edges


def neighbours(faces):
    by_vertex = {}
    for i, f in enumerate(faces):
        for v in f:
            by_vertex.setdefault(v, set()).add(i)
    return [set().union(*(by_vertex[v] for v in f)) for f in faces]


def crossings(points, faces, near):
    tree = BVHTree.FromPolygons(points, faces)
    return len({i for i, j in tree.overlap(tree) if i < j and j not in near[i]})


def volume(points, faces):
    total = 0.0
    for f in faces:
        a = points[f[0]]
        for i in range(1, len(f) - 1):
            total += a.dot(points[f[i]].cross(points[f[i + 1]]))
    return total / 6


def lengths(points, edges):
    return [(points[a] - points[b]).length for a, b in edges]


def deform_weights(obj, rig):
    names = {g.index: g.name for g in obj.vertex_groups
             if g.name in rig.data.bones and rig.data.bones[g.name].use_deform}
    return [{names[g.group]: g.weight for g in v.groups if g.group in names and g.weight > 1e-4}
            for v in obj.data.vertices]


def ik_targets(rig):
    for bone in rig.pose.bones:
        for c in bone.constraints:
            if c.type == "IK" and c.target and c.influence > 0.99 and c.use_tail and not c.mute:
                yield bone, c


def ik_miss(rig):
    worst, who = 0.0, None
    for bone, c in ik_targets(rig):
        goal = c.target.matrix_world
        if c.target.type == "ARMATURE" and c.subtarget:
            goal = goal @ c.target.pose.bones[c.subtarget].matrix
        miss = (rig.matrix_world @ bone.tail - goal.translation).length
        if miss > worst:
            worst, who = miss, bone.name
    return worst, who


def main():
    parser = Parser(prog="rig_check.py")
    parser.add_argument("--loop", action="store_true")
    parser.add_argument("--feet", default="")
    parser.add_argument("--tolerance", type=float)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])

    scene, layer = bpy.context.scene, bpy.context.view_layer
    pairs = []
    for obj in scene.objects:
        if obj.type == "MESH" and obj.visible_get():
            rig = next((m.object for m in obj.modifiers if m.type == "ARMATURE" and m.object), None)
            if rig:
                pairs.append((obj, rig))
    if not pairs:
        finish(False, 1, errors=["no visible mesh has an Armature modifier: nothing will move"])
    rigs = list({rig.name: rig for _, rig in pairs}.values())
    metre = (scene.unit_settings.scale_length or 1.0) * 1000     # one Blender unit, in mm
    errors, warnings, report = [], [], {}

    for rig in rigs:
        rig.data.pose_position = "REST"         # in memory only: this script never saves
    layer.update()
    rest = {}
    for obj, rig in pairs:
        points, faces, edges = evaluated(obj)
        near = neighbours(faces)
        rest[obj.name] = dict(faces=faces, edges=edges, near=near, lengths=lengths(points, edges),
                              volume=volume(points, faces), crossings=crossings(points, faces, near), points=points)
    heights = [p.z for r in rest.values() for p in r["points"]]
    height = max(heights) - min(heights)
    tolerance = args.tolerance / metre if args.tolerance is not None else height * 0.005

    weights = {}
    for obj, rig in pairs:
        w = weights[obj.name] = deform_weights(obj, rig)
        none, many = sum(not x for x in w), sum(len(x) > 4 for x in w)
        faces = {}
        for p in obj.data.polygons:
            for key in p.edge_keys:
                faces[key] = faces.get(key, 0) + 1
        opened = sum(n != 2 for n in faces.values())
        scale = max(abs(s) for s in obj.matrix_world.to_scale())
        verts = obj.data.vertices
        tiny = sum((verts[a].co - verts[b].co).length * scale < height * TINY for a, b in faces)
        report[obj.name] = {"vertices": len(w), "without_weight": none, "open_edges": opened, "tiny_edges": tiny}
        if none:
            hint = " (automatic weights failed: weld vertices closer than 0.1 % of the height and try again)" \
                if none == len(w) else ""
            errors.append(f"{obj.name}: {none} of {len(w)} vertices have no weight{hint}")
        if many:
            warnings.append(f"{obj.name}: {many} vertices follow more than 4 bones (many game engines drop the rest)")
        if opened:
            warnings.append(f"{obj.name}: {opened} open or non-manifold edges")
        if tiny:
            warnings.append(f"{obj.name}: {tiny} microscopic edges")

    feet = [f.strip() for f in args.feet.split(",") if f.strip()]
    soles = {}
    for foot in feet:
        owner = next(((o, r) for o, r in pairs if foot in r.data.bones), None)
        if not owner:
            usage(f"--feet: there is no bone called {foot}")
        obj = owner[0]
        if len(weights[obj.name]) != len(rest[obj.name]["points"]):
            usage(f"{obj.name}: a modifier changes the number of vertices; hide it to check the feet")
        mine = [i for i, w in enumerate(weights[obj.name]) if w.get(foot, 0) > 0.5]
        if not mine:
            errors.append(f"{foot}: no vertex follows this foot")
            continue
        low = min(rest[obj.name]["points"][i].z for i in mine)
        soles[foot] = (obj.name, [i for i in mine if rest[obj.name]["points"][i].z < low + height * 0.01])

    for rig in rigs:
        rig.data.pose_position = "POSE"
    start, end = scene.frame_start, scene.frame_end
    actions = [r.animation_data.action for r in rigs if r.animation_data and r.animation_data.action]
    if args.loop:
        if not actions:
            usage("--loop needs an armature with an active action")
        start = round(min(a.frame_range[0] for a in actions))
        end = round(max(a.frame_range[1] for a in actions))
    frames = list(range(start, end + 1)) if actions else [scene.frame_current]
    step = -(-len(frames) // MAX_FRAMES)
    worst = {o.name: dict(crossings=(0, None), stretch=(1.0, None), volume=(0.0, None)) for o, _ in pairs}
    sole_at, miss, first = {f: {} for f in soles}, (0.0, None, None), None
    for n, frame in enumerate(frames):
        scene.frame_set(frame)
        now = {}
        for obj, _ in pairs:
            points = now[obj.name] = evaluated(obj)[0]
            r, w = rest[obj.name], worst[obj.name]
            if len(points) != len(r["points"]) or n % step:
                continue
            count = crossings(points, r["faces"], r["near"]) - r["crossings"]
            if count > w["crossings"][0]:
                w["crossings"] = (count, frame)
            ratios = sorted(b / a for a, b in zip(r["lengths"], lengths(points, r["edges"])) if a > height * 1e-3)
            if ratios and ratios[int(len(ratios) * 0.99)] > w["stretch"][0]:
                w["stretch"] = (round(ratios[int(len(ratios) * 0.99)], 2), frame)
            change = 100 * (volume(points, r["faces"]) / r["volume"] - 1) if r["volume"] else 0.0
            if abs(change) > abs(w["volume"][0]):
                w["volume"] = (round(change, 1), frame)
        for foot, (name, ids) in soles.items():
            sole_at[foot][frame] = [now[name][i] for i in ids]
        for rig in rigs:
            distance, who = ik_miss(rig)
            if distance > miss[0]:
                miss = (distance, who, frame)
        first = first or now
        last = now

    for name, w in worst.items():
        report[name].update({k: {"value": v, "frame": f} for k, (v, f) in w.items()})
        if w["crossings"][0] > len(rest[name]["faces"]) * 0.01:
            warnings.append(f"{name}: crosses itself at frame {w['crossings'][1]} ({w['crossings'][0]} faces): look at it")
        if w["stretch"][0] > 1.5:
            warnings.append(f"{name}: 1 % of the edges stretch over {w['stretch'][0]}x at frame {w['stretch'][1]}: look at it")
    if miss[0] > tolerance:
        warnings.append(f"{miss[1]}: {miss[0] * metre:.1f} mm short of its IK target at frame {miss[2]}")

    extra = {}
    if args.loop:
        jump = max((a - b).length for name in first for a, b in zip(first[name], last[name])) * metre
        extra["loop_gap_mm"] = round(jump, 2)
        if jump > tolerance * metre:
            errors.append(f"the loop jumps {jump:.1f} mm between frames {start} and {end}")
    if soles:
        moves = []                              # displacement of each planted sole between two frames
        for foot, by_frame in sole_at.items():
            sink = min((min(p.z for p in ps), f) for f, ps in by_frame.items())
            extra.setdefault("feet", {})[foot] = {"lowest_mm": round(sink[0] * metre, 1)}
            if sink[0] < -tolerance:
                errors.append(f"{foot}: sinks {-sink[0] * metre:.1f} mm into the ground at frame {sink[1]}")
            down = {f for f, ps in by_frame.items() if max(p.z for p in ps) < height * 0.01 + tolerance}
            extra["feet"][foot]["frames_down"] = len(down)
            for f in down & {d - 1 for d in down}:
                pair = list(zip(by_frame[f], by_frame[f + 1]))
                moves.append((foot, f, *(statistics.mean(b[i] - a[i] for a, b in pair) for i in (0, 1))))
        if moves:
            ground = [statistics.median(m[i] for m in moves) for i in (2, 3)]
            slide, foot, frame = max((((x - ground[0]) ** 2 + (y - ground[1]) ** 2) ** 0.5, foot, f) for foot, f, x, y in moves)
            extra["slide_mm_per_frame"] = round(slide * metre, 2)
            extra["ground_mm_per_frame"] = [round(g * metre, 2) for g in ground]
            if slide > tolerance:
                errors.append(f"{foot}: slides {slide * metre:.1f} mm between frames {frame} and {frame + 1}")
        else:
            warnings.append("no foot stays on the ground for two frames in a row: sliding not checked")

    finish(not errors, 1 if errors else 0, height_mm=round(height * metre, 1), tolerance_mm=round(tolerance * metre, 2),
           frames=[frames[0], frames[-1]], meshes=report, **extra, errors=errors, warnings=warnings)


try:
    main()
except Exception as e:  # noqa: BLE001 - always end with a RESULT line
    finish(False, 1, error=f"{type(e).__name__}: {e}")
