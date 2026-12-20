# SPDX-License-Identifier: GPL-2.0-or-later
import resource

import bmesh
import bpy
import solids  # Registers BLENDER_SOLIDS_PATH before the Manifold import.
import manifold3d as md
import numpy as np


def load_part(path):
    global mesh, verts, faces, base, bit
    for o in list(bpy.data.objects):
        if o.type == "MESH":
            old = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if not old.users:
                bpy.data.meshes.remove(old)
    lines = open(path).read().splitlines()
    verts = np.array(
        [s.split()[1:] for s in lines if s.startswith("v ")], dtype=np.float32
    )
    faces = (
        np.array([s.split()[1:] for s in lines if s.startswith("f ")], dtype=np.uint32)
        - 1
    )
    mesh = bpy.data.meshes.new("input")
    mesh.from_pydata(verts.tolist(), [], faces.tolist())
    base = bpy.data.objects.new("source", mesh)
    bpy.context.scene.collection.objects.link(base)
    bpy.ops.mesh.primitive_cube_add(size=2, location=(6.713, 0, 0))
    bit = bpy.context.object
    bit.scale = (6, 7, 7)
    bpy.context.view_layer.update()


class Raw(solids.Prism):
    def __init__(self):
        pass

    def build(self, force):
        a = md.Manifold(md.Mesh(verts, faces))
        b = md.Manifold.cube((12, 14, 14), True).translate((6.713, 0, 0))
        return a - b, "3d"


def clean():
    o = bpy.data.objects.get("cut")
    if o:
        me = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        bpy.data.meshes.remove(me)


def edit(mode):
    if mode == "Manifold":
        v = Raw().commit("cut")["volume"]
    else:
        mod = base.modifiers.new("cut", "BOOLEAN")
        try:
            mod.solver = mode
            mod.operation = "DIFFERENCE"
            mod.object = bit
            g = bpy.context.evaluated_depsgraph_get()
            me = bpy.data.meshes.new_from_object(base.evaluated_get(g))
        finally:
            base.modifiers.remove(mod)
        o = bpy.data.objects.new("cut", me)
        bpy.context.scene.collection.objects.link(o)
        bm = bmesh.new()
        bm.from_mesh(me)
        v = bm.calc_volume(signed=True)
        bad = sum(not e.is_manifold or not e.is_contiguous for e in bm.edges)
        bm.free()
        if bad:
            raise ValueError(f"{bad} invalid edges")
    return [v, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss]
