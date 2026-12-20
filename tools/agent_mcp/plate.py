# SPDX-License-Identifier: GPL-2.0-or-later
# Executed by bench.py within Blender. A single combined cutter mesh.
import math

import bmesh
from mathutils import Matrix


def make_plate(solver, n):
    w = 6 if n == 20 else 10
    objects = []

    def build(name, bm):
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(obj)
        objects.append(obj)
        return obj

    try:
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1, matrix=Matrix.Diagonal((10, w, 0.5, 1)))
        plate = build("plate", bm)
        # Replicate a single cutter into one mesh without repeated BMesh operators.
        ring = [
            (0.15 * math.cos(i * math.tau / 32), 0.15 * math.sin(i * math.tau / 32))
            for i in range(32)
        ]
        verts, faces = [], []
        for i in range(n):
            x = i % 10 - 4.5
            y = (i // 10) * 3 - 1.5 if n == 20 else (i // 10) - 4.5
            k = len(verts)
            verts.extend((x + dx, y + dy, z) for z in (-0.5, 0.5) for dx, dy in ring)
            faces.extend(
                [tuple(range(k + 31, k - 1, -1)), tuple(range(k + 32, k + 64))]
            )
            for j in range(32):
                a, b = k + j, k + (j + 1) % 32
                faces.append((a, b, b + 32, a + 32))
        mesh = bpy.data.meshes.new("bit")
        mesh.from_pydata(verts, [], faces)
        bit = bpy.data.objects.new("bit", mesh)
        bpy.context.scene.collection.objects.link(bit)
        objects.append(bit)
        mod = plate.modifiers.new("holes", "BOOLEAN")
        mod.operation = "DIFFERENCE"
        mod.solver = solver
        mod.object = bit
        graph = bpy.context.evaluated_depsgraph_get()
        bm = bmesh.new()
        bm.from_mesh(plate.evaluated_get(graph).data)
        volume = bm.calc_volume(signed=True)
        genus = 1 - (len(bm.verts) - len(bm.edges) + len(bm.faces)) / 2
        ok = (
            all(e.is_manifold and e.is_contiguous for e in bm.edges)
            and genus == n
            and abs(volume - (5 * w - n * 8 * 0.15**2 * math.sin(math.pi / 16))) < 1e-5
        )
        bm.free()
        return dict(valid=ok, volume=volume, genus=genus)
    finally:
        for obj in objects:
            mesh = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.meshes.remove(mesh)
