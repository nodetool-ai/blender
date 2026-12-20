# SPDX-License-Identifier: GPL-2.0-or-later
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

os.environ["BLENDER_SOLIDS_PATH"] = os.getenv("BLENDER_SOLIDS_PATH", "/tmp/m313")


def start(cmd):
    p = subprocess.Popen(cmd, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    send(
        p,
        "initialize",
        dict(
            protocolVersion="2024-11-05",
            capabilities={},
            clientInfo=dict(name="test", version="1"),
        ),
    )
    p.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
    p.stdin.flush()
    return p


uid = 0


def send(p, method, params):
    global uid
    uid += 1
    p.stdin.write(
        json.dumps(dict(jsonrpc="2.0", id=uid, method=method, params=params)) + "\n"
    )
    p.stdin.flush()
    r = json.loads(p.stdout.readline())
    if "error" in r:
        raise ValueError(r["error"])
    return r["result"]


def call(p, name, **kw):
    r = send(p, "tools/call", dict(name=name, arguments=kw))
    t = r["content"][0]["text"]
    if r.get("isError"):
        raise ValueError(t[-180:])
    return t


def blender(code):
    return json.loads(call(b, "execute", code=code))["result"]


def rss(p):
    return int(
        re.search(r"VmHWM:\s+(\d+)", Path(f"/proc/{p.pid}/status").read_text())[1]
    )


b = start([sys.executable, "blender/tools/agent_mcp/server.py"])
s = start(["native/sculta-mcp"])
import ast
import statistics

blender(Path("run/buildworker.py").read_text())
for c in json.load(open("run/cases.json")):
    if int(c["id"].split("_")[0]) not in (61, 62, 64, 65, 67, 69, 70, 92, 95, 97, 99):
        continue
    parts = []
    for a in ast.parse(c["code"]).body:
        if isinstance(a, ast.Expr):
            assert a.value.func.id == "units"
            continue
        fn = a.value
        assert fn.func.id in ("box", "cyl", "cone")
        parts.append(
            (
                a.targets[0].id,
                fn.func.id,
                [ast.literal_eval(x) for x in fn.args],
                {
                    k.arg: k.value.id if k.arg == "axis" else ast.literal_eval(k.value)
                    for k in fn.keywords
                },
            )
        )
    samples = {"Sculta": [], "unique": [], "shared": []}
    for i in range(10):
        keys = list(samples)
        for k in keys[i % 3 :] + keys[: i % 3]:
            if k == "Sculta":
                call(s, "tx", action="reset")
                t = time.perf_counter_ns()
                text = call(s, "eval", code=c["code"], strict=True)
                ms = (time.perf_counter_ns() - t) / 1e6
                vols = re.findall(r"WT=ok NM=0 B=0 g=0 vol=([\d.]+)", text)
                assert len(vols) == len(parts), text
                ref = sum(map(float, vols))
            else:
                blender("clear_all()")
                cmd = f"result=build({parts!r},{k == 'shared'})"
                t = time.perf_counter_ns()
                count, vol = blender(cmd)
                ms = (time.perf_counter_ns() - t) / 1e6
                assert (
                    count == len(parts)
                    and abs(vol - ref) < 0.00051 * count + ref * 0.00001
                ), (c["id"], vol, ref)
            if i:
                samples[k].append(round(ms, 4))
    print(
        json.dumps(
            dict(
                name=c["id"],
                samples=samples,
                median={k: statistics.median(v) for k, v in samples.items()},
            )
        ),
        flush=True,
    )
for p in (s, b):
    p.stdin.close()
    p.wait()
