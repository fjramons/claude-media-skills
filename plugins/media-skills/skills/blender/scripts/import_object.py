"""Import into the open scene an object that object_library.py downloaded.

Copy this file next to the project's bpy script, then:
    import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import import_object
    holder = import_object.load("/project/assets/models/NAME")     # an empty that carries the object

The object ends up at real size, centred on the world origin and standing on Z=0. Move, rotate or
scale the returned empty: its meshes follow.
"""
import json
import os

import bpy
from mathutils import Matrix, Vector


def load(folder):
    with open(os.path.join(folder, "object.json"), encoding="utf-8") as f:
        info = json.load(f)
    path = os.path.join(folder, *info["main"].split("/"))
    before = set(bpy.data.objects)
    kind = path.rsplit(".", 1)[1].lower()
    if kind.startswith("usd"):       # with instancing, the parts of an object come loose
        bpy.ops.wm.usd_import(filepath=path, support_scene_instancing=False)
    elif kind in ("glb", "gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif kind == "obj":              # the scanned products are stored with Z up
        bpy.ops.wm.obj_import(filepath=path, forward_axis="Y", up_axis="Z")
    else:
        raise ValueError(f"unknown format: {path}")
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH" and o.data.vertices]
    if not meshes:
        raise ValueError(f"{path} has no mesh")
    bpy.context.view_layer.update()
    if any(m.type == "ARMATURE" for o in meshes for m in o.modifiers):
        roots = [o for o in new if o.parent not in new]       # rigged: keep its own structure
    else:                                                     # drop lights, cameras and simulation helpers
        worlds = {o.name: o.matrix_world.copy() for o in meshes}
        for o in meshes:
            o.parent = None
            o.matrix_world = worlds[o.name]
        for o in new:
            if o not in meshes:
                bpy.data.objects.remove(o)
        roots = meshes
    points = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    low = Vector(min(p[i] for p in points) for i in range(3))
    high = Vector(max(p[i] for p in points) for i in range(3))
    # A file in mm or cm would come in huge: use the size that the library states
    scale, stated = 1.0, info.get("cm")
    if stated and max(stated) > 0:
        ratio = max(stated) / 100 / max(high - low)
        if not 0.5 < ratio < 2:
            scale = ratio
    move = Matrix.Scale(scale, 4) @ Matrix.Translation(-Vector(((low.x + high.x) / 2, (low.y + high.y) / 2, low.z)))
    holder = bpy.data.objects.new(info["title"][:60], None)
    bpy.context.scene.collection.objects.link(holder)
    holder.empty_display_size = max(high - low) * scale / 4
    for o in roots:
        o.matrix_world = move @ o.matrix_world
        o.parent = holder
    bpy.context.view_layer.update()
    size = [round(100 * x * scale, 1) for x in high - low]
    faces = sum(len(o.data.polygons) for o in meshes)
    print(f"IMPORTED {info['id']}: {size} cm, {len(meshes)} meshes, {faces} faces, rescaled x{scale:.4g}")
    return holder
