# SPDX-License-Identifier: GPL-2.0-or-later
"""Deferred Z-aligned solid cuts. Loaded only when requested."""

import math
import os
import sys

import bmesh
import bpy
import numpy as np

if os.getenv("BLENDER_SOLIDS_PATH"):
    sys.path.insert(0, os.environ["BLENDER_SOLIDS_PATH"])
import manifold3d as m


def positive(*values):
    if not all(math.isfinite(x) and x > 0 for x in values):
        raise ValueError("Expected finite positive dimensions")


class Prism:
    def __init__(self, profile, height):
        positive(height)
        self.profile, self.height = profile, height
        self.cuts = []

    def cut(self, tool, at=((0, 0, 0),)):
        if tool.cuts or tool is self:
            raise ValueError("Expected an uncut primitive tool")
        for point in at:
            x, y, z = point
            if not all(map(math.isfinite, point)):
                raise ValueError("Invalid translation")
            self.cuts.append((tool.profile, tool.height, x, y, z))
        return self

    def build(self, force_3d=False):
        h = self.height
        if not force_3d and all(
            depth >= h + 2 * abs(z) for _, depth, x, y, z in self.cuts
        ):
            # For constant cross sections the difference commutes with extrusion.
            sections = [self.profile] + [
                p.translate((x, y)) for p, _, x, y, _ in self.cuts
            ]
            profile = m.CrossSection.batch_boolean(sections, m.OpType.Subtract)
            return profile.extrude(h).translate((0, 0, -h / 2)), "profile"
        base = self.profile.extrude(h).translate((0, 0, -h / 2))
        cache = {}
        operands = [base]
        for p, d, x, y, z in self.cuts:
            key = (id(p), d)
            if key not in cache:
                cache[key] = p.extrude(d)
            operands.append(cache[key].translate((x, y, z - d / 2)))
        return m.Manifold.batch_boolean(operands, m.OpType.Subtract), "3d"

    def commit(self, name, force_3d=False, location=(0, 0, 0)):
        solid, route = self.build(force_3d)
        if solid.status() != m.Error.NoError or solid.is_empty():
            raise ValueError("Empty or invalid solid")
        data = solid.to_mesh()
        verts = np.ascontiguousarray(data.vert_properties[:, :3], dtype=np.float32)
        faces = np.ascontiguousarray(data.tri_verts, dtype=np.int32)
        mesh = bpy.data.meshes.new(name)
        bm = bmesh.new()
        obj = None
        try:
            mesh.vertices.add(len(verts))
            mesh.vertices.foreach_set("co", verts.ravel())
            mesh.loops.add(faces.size)
            mesh.loops.foreach_set("vertex_index", faces.ravel())
            mesh.polygons.add(len(faces))
            mesh.polygons.foreach_set(
                "loop_start", np.arange(0, faces.size, 3, dtype=np.int32)
            )
            mesh.update(calc_edges=True)
            bm.from_mesh(mesh)
            volume = bm.calc_volume(signed=True)
            if not all(
                e.is_contiguous and e.is_manifold for e in bm.edges
            ) or not math.isclose(volume, solid.volume(), rel_tol=1e-5):
                raise ValueError("Blender mesh conversion failed validation")
            obj = bpy.data.objects.new(name, mesh)
            obj.location = location
            bpy.context.scene.collection.objects.link(obj)
            return dict(
                name=obj.name,
                route=route,
                volume=volume,
                triangles=len(faces),
                euler=len(bm.verts) - len(bm.edges) + len(bm.faces),
            )
        except Exception:
            if obj is not None:
                bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.meshes.remove(mesh)
            raise
        finally:
            bm.free()


def box(x, y, z):
    positive(x, y, z)
    return Prism(m.CrossSection.square((x, y), True), z)


def cylinder(radius, height, segments=32):
    positive(radius, height)
    if not isinstance(segments, int) or segments < 3:
        raise ValueError("Expected at least three segments")
    return Prism(m.CrossSection.circle(radius, segments), height)
