# SPDX-License-Identifier: GPL-2.0-or-later
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path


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


src = Path(__file__).with_name("cut.py").read_text()
for mode in ("vanilla", "headless"):
    vanilla = mode == "vanilla"
    t0 = time.perf_counter()
    v = start(
        [sys.executable, "-m", "blender_mcp"]
        if vanilla
        else [sys.executable, "blender/tools/agent_mcp/server.py"]
    )
    print(mode, "MCP init", time.perf_counter() - t0, flush=True)

    def execute(code):
        t = time.perf_counter_ns()
        text = call(v, "execute_blender_code" if vanilla else "execute", code=code)
        ms = (time.perf_counter_ns() - t) / 1e6
        if vanilla:
            if "Code executed successfully:" not in text:
                raise RuntimeError(text[-500:])
            out = json.loads(text.split("RESULT:")[-1])
        else:
            out = json.loads(text)["result"]
        return [round(ms, 4), *out]

    def cmd(body, expr):
        return (
            "import bpy,json,time\nns=bpy.app.driver_namespace\nt=time.perf_counter_ns()\n"
            + body
            + "\nvalue="
            + expr
            + "\nresult=[(time.perf_counter_ns()-t)/1e6,value]"
            + ("\nprint('RESULT:'+json.dumps(result))" if vanilla else "")
        )

    print(
        "setup",
        execute(
            cmd(
                "ns['tests']={}\nexec(" + repr(src) + ",ns['tests'])",
                "bpy.app.version_string",
            )
        ),
        flush=True,
    )
    with open("run/" + mode + ".jsonl", "w") as f:
        for label, body, expr in [
            ("noop", "pass", "1"),
            (
                "move",
                "bpy.data.objects['Cube'].location.x+=0.01",
                "bpy.data.objects['Cube'].location.x",
            ),
            ("inspect", "pass", "list(bpy.data.objects['Cube'].location)"),
        ]:
            samples = [execute(cmd(body, expr)) for _ in range(22)]
            print(json.dumps(dict(name=label, samples=samples[2:])), file=f, flush=True)
        for idx, line in enumerate(open("run/ref")):
            name, orig, ref, n, valid = json.loads(line)
            path = str(Path("run/obj", name + ".obj").resolve())
            execute(cmd(f"ns['tests']['load_part']({path!r})", "1"))
            samples = []
            for i in range(4):
                try:
                    sample = execute(
                        cmd("ns['tests']['clean']()", "ns['tests']['edit']('FAST')")
                    )
                    if abs(sample[2][0] - ref) > max(0.00051, ref * 0.0001):
                        raise ValueError("volume")
                    samples.append(sample)
                except Exception as e:
                    samples.append(str(e)[-200:])
            print(
                json.dumps(dict(name=name, valid=valid, samples=samples[1:])),
                file=f,
                flush=True,
            )
            if idx % 20 == 0:
                print(mode, idx, samples[-1], flush=True)
    v.stdin.close()
    v.wait()
