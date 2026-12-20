# SPDX-License-Identifier: GPL-2.0-or-later
import asyncio
import base64
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

root = Path(__file__).resolve().parent


async def main(folder):
    config = StdioServerParameters(
        command=sys.executable,
        args=[str(root / "server.py")],
        env={**os.environ, "BLENDER_OUTPUT": folder},
    )
    stats = {}
    async with stdio_client(config) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def run(label, tool, **kw):
            t = time.perf_counter()
            r = await client.call_tool(tool, kw)
            elapsed = (time.perf_counter() - t) * 1000
            if r.isError:
                raise RuntimeError(r.content[0].text)
            stats.setdefault(label, []).append(elapsed)
            if tool == "preview":
                raw = base64.b64decode(r.content[0].data)
                assert (
                    raw.startswith(bytes.fromhex("89504e47"))
                    and int.from_bytes(raw[16:20], "big") == 384
                )
                return raw
            return json.loads(r.content[0].text)

        print((await run("cold", "inspect_scene"))["version"], flush=True)
        await run(
            "create",
            "execute",
            code="""cube=bpy.data.objects['Cube']
cube.name='Hero'
cube.modifiers.new('Round','BEVEL').width=.15
mat=bpy.data.materials.new('Blue')
mat.diffuse_color=(.03,.22,.85,1)
cube.data.materials.clear()
cube.data.materials.append(mat)
cube.keyframe_insert(data_path='rotation_euler',frame=1)
cube.rotation_euler.z=1.5
cube.keyframe_insert(data_path='rotation_euler',frame=60)
bpy.context.scene.frame_set(1)""",
        )
        before = await run("first_preview", "preview")
        for i in range(21):
            edit = await run("edit", "execute", code=f"cube.location.x={i / 20}")
            state = await run("inspect", "inspect_scene", name="Hero")
            assert abs(state["objects"][0]["location"][0] - i / 20) < 1e-6
        assert (
            await client.call_tool(
                "execute", {"revision": 0, "code": "cube.location.x=9"}
            )
        ).isError
        for i in range(7):
            assert await run("preview", "preview") != before
        saved = await run(
            "save", "save_blend", filename="hero.blend", revision=edit["revision"]
        )
        assert (
            await client.call_tool("save_blend", {"filename": "hero.blend"})
        ).isError
        await run("setup", "execute", code=(root / "plate.py").read_text())
        for solver, n in [("FAST", 20), ("EXACT", 20), ("FAST", 100), ("EXACT", 100)]:
            checks = []
            for i in range(8):
                r = await run(
                    solver + str(n),
                    "execute",
                    code=f"result=make_plate('{solver}',{n})",
                )
                checks.append(r["result"])
            print(solver, n, checks[-1], sum(x["valid"] for x in checks), flush=True)
    subprocess.run(
        [
            os.environ.get("BLENDER", "blender"),
            "-b",
            "--disable-autoexec",
            saved["path"],
            "--python-exit-code",
            "1",
            "--python-expr",
            "import bpy; o=bpy.data.objects['Hero']; assert o.location.x==1 and o.animation_data.action and o.active_material.name=='Blue' and 'Round' in o.modifiers and bpy.context.scene.render.resolution_x==1920",
        ],
        check=True,
    )
    for k, v in stats.items():
        print(
            k,
            round(
                statistics.median(v[1:] if k.startswith(("FAST", "EXACT")) else v), 3
            ),
            [round(x, 2) for x in v],
        )


with tempfile.TemporaryDirectory() as folder:
    asyncio.run(main(folder))
