# SPDX-License-Identifier: GPL-2.0-or-later
import asyncio
import json
import math
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

root = Path(__file__).resolve().parent


def area(r, n=32):
    return n * r * r * math.sin(math.tau / n) / 2


cases = [
    (
        "mill_slots_bores",
        10,
        106 - 20 * area(0.2),
        "box(10,6,2).cut(box(.25,4,1),[(-4+i*.4,0,.8) for i in range(20)]).cut(cylinder(.2,3),[(4.5,-2.5+.55*i,0) for i in range(10)])",
    ),
    (
        "plate20_batch",
        20,
        30 - 10 * area(0.15),
        "box(10,6,.5).cut(cylinder(.15,1),[(i%10-4.5,3*(i//10)-1.5,0) for i in range(20)])",
    ),
    (
        "plate100_batch",
        100,
        50 - 50 * area(0.15),
        "box(10,10,.5).cut(cylinder(.15,1),[(i%10-4.5,i//10-4.5,0) for i in range(100)])",
    ),
    (
        "flange72_batch",
        73,
        area(5, 96) - area(2, 64) - 24 * area(0.2) - 48 * area(0.12),
        """cylinder(5,1,96).cut(cylinder(2,2,64)).cut(cylinder(.2,2),ring(3.5,24)).cut(cylinder(.12,2),ring(4.4,48))""",
    ),
]


async def call(client, tool, **kw):
    t = time.perf_counter_ns()
    r = await client.call_tool(tool, kw)
    ms = (time.perf_counter_ns() - t) / 1e6
    text = r.content[0].text
    if r.isError:
        raise RuntimeError(text)
    return ms, text


async def main(folder):
    config = StdioServerParameters(
        command=sys.executable,
        args=[str(root / "server.py")],
        env={**os.environ, "BLENDER_OUTPUT": folder},
    )
    async with (
        stdio_client(config) as a,
        ClientSession(*a) as b,
        stdio_client(StdioServerParameters(command=sys.argv[1])) as c,
        ClientSession(*c) as s,
    ):
        await b.initialize()
        await s.initialize()
        await call(
            b,
            "execute",
            code="""from solids import box,cylinder
from math import sin,cos,tau
def ring(r,n):
    return [(r*cos(tau*i/n),r*sin(tau*i/n),0) for i in range(n)]
def clear_test():
    obj=bpy.data.objects.get('Test')
    if obj:
        mesh=obj.data
        bpy.data.objects.remove(obj,do_unlink=True)
        bpy.data.meshes.remove(mesh)
""",
        )
        _, test = await call(
            b,
            "execute",
            code="result=box(2,2,2).cut(box(1,1,1),[(0,0,1)]).commit('Test')",
        )
        v = json.loads(test)["result"]
        assert v["route"] == "3d" and abs(v["volume"] - 7.5) < 1e-5
        for case, n, vol, expr in cases:
            code = (Path(sys.argv[2]) / "bench/csg" / (case + ".sculta")).read_text()
            samples = {"sculta": [], "3d": [], "auto": []}
            for i in range(10):
                keys = list(samples)
                for k in keys[i % 3 :] + keys[: i % 3]:
                    if k == "sculta":
                        ms, text = await call(s, "eval", code=code, strict=True)
                        match = re.search(r"WT=ok NM=0 B=0 g=(\d+) vol=([\d.]+)", text)
                        assert (
                            match
                            and int(match[1]) == n
                            and abs(float(match[2]) - vol) < 0.00051
                        ), text
                    else:
                        ms, text = await call(
                            b,
                            "execute",
                            code=f"clear_test()\nresult={expr}.commit('Test',location=(0,0,{int(n == 10)}),force_3d={k == '3d'})",
                        )
                        data = json.loads(text)["result"]
                        assert (
                            data["route"]
                            == ("3d" if k == "3d" or n == 10 else "profile")
                            and data["euler"] == 2 - 2 * n
                            and abs(data["volume"] - vol) < 1e-5
                        ), data
                    if i:
                        samples[k].append(round(ms, 3))
            print(
                json.dumps(
                    dict(
                        case=case,
                        median_ms={k: statistics.median(v) for k, v in samples.items()},
                        samples=samples,
                    )
                ),
                flush=True,
            )
        _, text = await call(b, "save_blend", filename="flange.blend")
        subprocess.run(
            [
                os.environ.get("BLENDER", "blender"),
                "-b",
                "--disable-autoexec",
                json.loads(text)["path"],
                "--python-exit-code",
                "1",
                "--python-expr",
                "import bpy; m=bpy.data.objects['Test'].data; assert len(m.vertices)-len(m.edges)+len(m.polygons)==-144",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )


with tempfile.TemporaryDirectory() as folder:
    asyncio.run(main(folder))
