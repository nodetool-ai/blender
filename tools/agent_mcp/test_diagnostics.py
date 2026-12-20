# SPDX-License-Identifier: GPL-2.0-or-later
"""Integration checks with a real MCP client and background Blender."""

import asyncio
import base64
import io
import json
import os
import statistics
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image


async def main():
    config = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("server.py").resolve())],
        env=dict(os.environ),
    )
    async with stdio_client(config) as streams, ClientSession(*streams) as client:
        await client.initialize()
        assert {t.name for t in (await client.list_tools()).tools} == {
            "execute",
            "inspect_scene",
            "preview",
            "save_blend",
        }

        async def run(tool, **args):
            r = await client.call_tool(tool, args)
            if r.isError:
                raise RuntimeError(r.content[0].text)
            if tool == "preview":
                return Image.open(
                    io.BytesIO(base64.b64decode(r.content[0].data))
                ).convert("RGB")
            return json.loads(r.content[0].text)

        setup = await run(
            "execute",
            code="""
scene=bpy.context.scene
scene.camera=None
cube=bpy.data.objects['Cube']
cube.modifiers.new('Round','BEVEL').width=.25
mesh=bpy.data.meshes.new("Reversed")
mesh.from_pydata([(-1,0,0),(1,0,0),(1,0,2),(-1,0,2)],[],[(0,1,2),(0,3,2)])
obj=bpy.data.objects.new("Reversed",mesh)
scene.collection.objects.link(obj)
obj.location.x=25
def snapshot():
    return [bpy.context.scene.name, scene.camera is None, scene.render.engine, scene.render.filepath,
        cube.active_material.name, *[sorted((x.name,x.users) for x in group) for group in
        (bpy.data.scenes,bpy.data.objects,bpy.data.meshes,bpy.data.materials,bpy.data.cameras,bpy.data.worlds)]]
result=snapshot()
""",
        )
        geo = (await run("inspect_scene", name="Reversed", geometry=True))["geometry"]
        assert geo["boundary_edges"] == geo["non_manifold_edges"] == 4
        assert geo["inconsistent_winding_edges"] == 1
        face = await run(
            "preview", mode="orientation", view="front", width=128, target="Reversed"
        )
        assert face.getpixel((32, 32))[0] > 220 and face.getpixel((96, 96))[2] > 220
        for args in (
            {"mode": "wire", "target": "Light"},
            {"mode": "diagnostics", "view": "quad"},
            {"mode": "clay", "width": 20},
        ):
            assert (await client.call_tool("preview", args)).isError
        for mode, view in [("diagnostics", "iso"), ("clay", "quad")]:
            times = []
            for _ in range(6):
                start = time.perf_counter()
                sheet = await run(
                    "preview", mode=mode, view=view, target="Cube", width=768
                )
                times.append(1000 * (time.perf_counter() - start))
            print(mode, view, "warm median ms", round(statistics.median(times[1:]), 2))
            assert sheet.width == 768
            tiles = []
            for i in range(4):
                x, y = i % 2 * 384, (i // 2 + 1) * (sheet.height // 2)
                tile = sheet.crop((x, y - 384, x + 384, y))
                assert max(hi - lo for lo, hi in tile.getextrema()) > 60
                tiles.append(tile.tobytes())
            if mode == "diagnostics":
                assert len(set(tiles)) == 4
        state = await run("inspect_scene", name="Cube", geometry=True)
        assert state["revision"] == setup["revision"] and state["geometry"]["faces"] > 6
        assert (await run("execute", code="result=snapshot()"))["result"] == setup[
            "result"
        ]
        if os.getenv("BLENDER_SOLIDS_PATH"):
            solid = await run(
                "execute",
                code="""
from solids import box,cylinder
result=box(6,4,1).cut(cylinder(.3,2),[(-1,0,0),(1,0,0)]).commit("Plate")
""",
            )
            plate = (await run("inspect_scene", name="Plate", geometry=True))[
                "geometry"
            ]
            assert (
                plate["non_manifold_edges"] == 0
                and plate["triangles"] == solid["result"]["triangles"]
            )
            img = await run(
                "preview", mode="clay", target="Plate", view="top", width=198
            )
            assert img.getpixel((69, 99))[0] < 60 and img.getpixel((99, 99))[0] > 120
            print("Plate", solid["result"])
        print("PASS")


if __name__ == "__main__":
    asyncio.run(main())
