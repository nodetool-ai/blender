# SPDX-License-Identifier: GPL-2.0-or-later
"""Read evaluated meshes and render disposable inspection scenes."""

import base64
import tempfile
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

VIEWS = {"iso": (1, -1, 0.8), "front": (0, -1, 0), "right": (1, 0, 0), "top": (0, 0, 1)}
PASSES = {
    "clay": "Clay",
    "wire": "Triangle edges",
    "orientation": "Blue front / red back",
    "depth": "Near white / far dark",
}


def topology(obj):
    if obj.type != "MESH":
        raise ValueError("geometry requires a mesh")
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    bm = bmesh.new()
    try:
        bm.from_mesh(ev.data)
        return {
            "vertices": len(bm.verts),
            "edges": len(bm.edges),
            "faces": len(bm.faces),
            "triangles": len(ev.data.loop_triangles),
            "dimensions": list(ev.dimensions),
            "boundary_edges": sum(e.is_boundary for e in bm.edges),
            "non_manifold_edges": sum(not e.is_manifold for e in bm.edges),
            "inconsistent_winding_edges": sum(
                e.is_manifold and not e.is_contiguous for e in bm.edges
            ),
        }
    finally:
        bm.free()


def shader(mat, mode, radius):
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()

    def node(kind):
        return tree.nodes.new("ShaderNode" + kind)

    link = tree.links.new
    emission = node("Emission")
    link(emission.outputs[0], node("OutputMaterial").inputs["Surface"])
    geom = node("NewGeometry")
    if mode in ("wire", "orientation"):
        mix = node("MixRGB")
        if mode == "wire":
            wire = node("Wireframe")
            wire.use_pixel_size = True
            wire.inputs["Size"].default_value = 1.2
            link(wire.outputs[0], mix.inputs[0])
            mix.inputs[1].default_value = (0.65, 0.78, 0.9, 1)
            mix.inputs[2].default_value = (0.005, 0.01, 0.025, 1)
        else:
            link(geom.outputs["Backfacing"], mix.inputs[0])
            mix.inputs[1].default_value = (0.04, 0.24, 1, 1)
            mix.inputs[2].default_value = (1, 0.045, 0.02, 1)
        color = mix.outputs[0]
    else:
        remap = node("MapRange")
        if mode == "depth":
            link(node("CameraData").outputs["View Z Depth"], remap.inputs[0])
            values = (2 * radius, 3.65 * radius, 1, 0.035)
        else:
            dot = node("VectorMath")
            dot.operation = "DOT_PRODUCT"
            link(geom.outputs["Normal"], dot.inputs[0])
            dot.inputs[1].default_value = Vector((0.35, -0.65, 1)).normalized()
            link(dot.outputs["Value"], remap.inputs[0])
            values = (-0.35, 1, 0.055, 0.86)
        for i, v in enumerate(values, 1):
            remap.inputs[i].default_value = v
        color = remap.outputs[0]
    link(color, emission.inputs["Color"])


def preview(mode, view, target, width, samples):
    sheet = mode == "diagnostics" or view == "quad"
    if mode == "diagnostics" and view == "quad":
        raise ValueError("Choose one view for diagnostics or one pass for quad")
    if mode not in (*PASSES, "diagnostics") or view not in (*VIEWS, "quad"):
        raise ValueError("Unknown pass or view")
    if (
        not (64 <= width <= 2048 and 1 <= samples <= 64)
        or sheet
        and (width < 384 or width % 2)
    ):
        raise ValueError("Width 64..2048, sheets even and >=384, samples 1..64")
    dg = bpy.context.evaluated_depsgraph_get()
    sources = (
        [bpy.context.scene.objects[target]]
        if target
        else list(bpy.context.visible_objects)
    )
    ids = []

    def keep(block):
        ids.append(block)
        return block

    try:
        scene = keep(bpy.data.scenes.new("Inspection"))
        scene.world = keep(bpy.data.worlds.new("Background"))
        scene.world.color = (0.008, 0.012, 0.02)
        scene.view_settings.view_transform = "Standard"
        mat = keep(bpy.data.materials.new("Inspection"))
        points = []
        for src in sources:
            if src.type != "MESH":
                continue
            ev = src.evaluated_get(dg)
            if not ev.data.polygons:
                continue
            mesh = keep(bpy.data.meshes.new_from_object(ev))
            mesh.materials.clear()
            mesh.materials.append(mat)
            obj = keep(bpy.data.objects.new("Inspection", mesh))
            scene.collection.objects.link(obj)
            # Bake the full matrix, including shear from parent transforms.
            mesh.transform(ev.matrix_world)
            points.extend(ev.matrix_world @ Vector(p) for p in ev.bound_box)
        if not points:
            raise ValueError("No mesh faces to preview")
        lo, hi = [Vector([fn(axis) for axis in zip(*points)]) for fn in (min, max)]
        center = (lo + hi) * 0.5
        radius = max((hi - lo).length * 0.5, 0.001)
        lens = keep(bpy.data.cameras.new("Inspection"))
        camera = keep(bpy.data.objects.new("Inspection", lens))
        scene.collection.objects.link(camera)
        scene.camera = camera
        lens.type = "ORTHO"
        lens.clip_start = radius * 0.001
        lens.clip_end = radius * 8
        render = scene.render
        render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = samples
        scene.cycles.use_denoising = False
        render.resolution_percentage = 100
        render.resolution_x = render.resolution_y = width // 2 if sheet else width
        render.image_settings.file_format = "PNG"
        render.image_settings.compression = 5
        tiles = []
        with tempfile.TemporaryDirectory() as tmp:
            for angle in VIEWS if view == "quad" else [view]:
                direction = Vector(VIEWS[angle]).normalized()
                rotation = (-direction).to_track_quat("-Z", "Y")
                camera.location = center + direction * (3 * radius)
                camera.rotation_euler = rotation.to_euler()
                local = [rotation.inverted() @ (p - center) for p in points]
                lens.ortho_scale = max(
                    radius * 0.01, 2.2 * max(max(abs(p.x), abs(p.y)) for p in local)
                )
                for kind in PASSES if mode == "diagnostics" else [mode]:
                    shader(mat, kind, radius)
                    path = Path(tmp) / f"{angle}-{kind}.png"
                    render.filepath = str(path)
                    if "FINISHED" not in bpy.ops.render.render(
                        scene=scene.name, write_still=True
                    ):
                        raise RuntimeError("Diagnostic render cancelled")
                    png = base64.b64encode(path.read_bytes()).decode()
                    if not sheet:
                        return {"png": png}
                    tiles.append(
                        (angle.title() if view == "quad" else PASSES[kind], png)
                    )
        return {"tiles": tiles}
    finally:
        bpy.data.batch_remove(ids=ids)
