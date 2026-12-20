# SPDX-License-Identifier: GPL-2.0-or-later
import base64
import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

import bpy

# Separate protocol replies from Blender's native logs and Python print().
wire = os.fdopen(os.dup(1), "w")
with open(os.devnull, "w") as sink:
    os.dup2(sink.fileno(), 1)
output = Path(os.getenv("BLENDER_OUTPUT", ".")).resolve(strict=True)
sys.path.insert(0, str(Path(__file__).resolve().parent))
scope = {"bpy": bpy, "__name__": "__main__"}
revision = 0


def render(scene, width, samples):
    if not scene.camera or not (64 <= width <= 2048 and 1 <= samples <= 64):
        raise ValueError("Need camera, width 64..2048 and samples 1..64")
    r = scene.render
    height = max(1, round(width * r.resolution_y / r.resolution_x))
    if height > 2048:
        raise ValueError("Reduce width for this portrait scene")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "preview.png"
        changes = [
            (r, "engine", "CYCLES"),
            (scene.cycles, "device", "CPU"),
            (scene.cycles, "samples", samples),
            (scene.cycles, "use_denoising", False),
            (r, "resolution_percentage", 100),
            (r, "resolution_x", width),
            (r, "resolution_y", height),
            (r, "filepath", str(path)),
            (r.image_settings, "file_format", "PNG"),
            (r.image_settings, "compression", 5),
        ]
        previous = [(obj, key, getattr(obj, key)) for obj, key, _ in changes]
        try:
            for obj, key, value in changes:
                setattr(obj, key, value)
            bpy.ops.render.render(write_still=True)
            return {"png": base64.b64encode(path.read_bytes()).decode()}
        finally:
            for obj, key, value in reversed(previous):
                setattr(obj, key, value)


def run(q):
    global revision
    if q.get("revision") not in (None, revision):
        raise ValueError(f"Stale revision. Current revision is {revision}")
    scene = bpy.context.scene
    if q["op"] == "execute":
        revision += 1
        scope.pop("result", None)
        exec(compile(q["code"], "<agent>", "exec"), scope)
        return {"result": scope.get("result")}
    if q["op"] == "inspect":
        extra = {}
        if q.get("geometry"):
            from diagnostics import topology

            if not q["name"]:
                raise ValueError("Supply a mesh name for geometry")
            extra["geometry"] = topology(scene.objects[q["name"]])
        start = q["offset"]
        if start < 0 or not 1 <= q["limit"] <= 200:
            raise ValueError("Need offset >= 0 and limit 1..200")
        objects = (
            [scene.objects[q["name"]]]
            if q["name"]
            else scene.objects[start : start + q["limit"]]
        )
        return {
            **extra,
            "version": bpy.app.version_string,
            "count": len(scene.objects),
            "objects": [
                dict(
                    name=o.name,
                    type=o.type,
                    location=list(o.location),
                    scale=list(o.scale),
                    rotation_mode=o.rotation_mode,
                    rotation=list(
                        o.rotation_quaternion
                        if o.rotation_mode == "QUATERNION"
                        else o.rotation_axis_angle
                        if o.rotation_mode == "AXIS_ANGLE"
                        else o.rotation_euler
                    ),
                )
                for o in objects
            ],
        }
    if q["op"] == "preview":
        if q.get("mode", "camera") != "camera":
            import diagnostics

            return diagnostics.preview(
                q["mode"], q["view"], q["target"], q["width"], q["samples"]
            )
        if q.get("target") or q.get("view", "iso") != "iso":
            raise ValueError("Select a diagnostic mode to use target or view")
        return render(scene, q["width"], q["samples"])
    if q["op"] == "save":
        name = q["filename"]
        path = output / name
        if Path(name).name != name or path.suffix != ".blend" or os.path.lexists(path):
            raise ValueError("Choose a new .blend basename")
        if "FINISHED" not in bpy.ops.wm.save_as_mainfile(
            filepath=str(path), check_existing=False
        ):
            raise RuntimeError("Save failed")
        return {"path": str(path), "bytes": path.stat().st_size}
    raise ValueError("Unknown request")


for line in sys.stdin:
    start = time.perf_counter()
    try:
        data = run(json.loads(line))
        reply = json.dumps(
            dict(
                data, revision=revision, worker_ms=(time.perf_counter() - start) * 1000
            ),
            allow_nan=False,
        )
    except Exception:
        reply = json.dumps(
            {"error": f"Revision {revision}\n" + traceback.format_exc(limit=4)}
        )
    print("@agent@" + reply, file=wire, flush=True)
