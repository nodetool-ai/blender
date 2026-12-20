# SPDX-License-Identifier: GPL-2.0-or-later
import math

import bmesh
import bpy


def clear_all():
    bpy.data.batch_remove(list(bpy.data.objects) + list(bpy.data.meshes))


def build(parts, shared):
    cache = {}
    vol = 0
    bounds = []
    for name, kind, dims, opts in parts:
        key = kind, tuple(dims), opts.get("segs", 32)
        if not shared or key not in cache:
            bm = bmesh.new()
            if kind == "box":
                bmesh.ops.create_cube(bm, size=1)
                bmesh.ops.scale(bm, vec=dims, verts=bm.verts[:])
            else:
                bmesh.ops.create_cone(
                    bm,
                    segments=key[2],
                    cap_ends=True,
                    cap_tris=False,
                    radius1=dims[0],
                    radius2=dims[-2],
                    depth=dims[-1],
                )
            assert all(e.is_contiguous for e in bm.edges)
            me = bpy.data.meshes.new(name)
            bm.to_mesh(me)
            cache[key] = me, bm.calc_volume(signed=True)
            bm.free()
        me, v = cache[key]
        vol += v
        obj = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(obj)
        obj.location = opts.get("at", (0, 0, 0))
        if "z0" in opts:
            obj.location.z = opts["z0"] + dims[-1] / 2
        obj.rotation_euler = tuple(
            map(
                math.radians,
                opts.get(
                    "rot",
                    {"x": (0, 90, 0), "y": (-90, 0, 0), "z": (0, 0, 0)}[
                        opts.get("axis", "z")
                    ],
                ),
            )
        )
    bpy.context.view_layer.update()
    return len(bpy.context.scene.objects), vol
