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
blender(Path("run/testworker.py").read_text())
for idx, line in enumerate(open("run/ref")):
    name, orig, ref, n, valid = json.loads(line)
    path = str(Path("run/obj", name + ".obj").resolve())
    row = dict(name=name, faces=n, volume=ref, valid_input=valid)
    call(s, "tx", action="reset")
    blender(f"load_part({path!r})")
    try:
        call(s, "eval", code=f'source=load("{path}")', strict=True)
    except Exception as e:
        row["load_error"] = str(e)
    keys = ["Sculta", "FAST", "EXACT", "Manifold"]
    for j in range(4):
        for mode in keys[(idx + j) % 4 :] + keys[: (idx + j) % 4]:
            m = row.setdefault(mode, dict(ms=[], errors=[]))
            try:
                if mode != "Sculta":
                    blender("clean()")
                t = time.perf_counter_ns()
                if mode == "Sculta":
                    text = call(
                        s,
                        "eval",
                        code="cutpart=source | cut(box(12,14,14,at=(6.713,0,0)))",
                        strict=True,
                    )
                    ms = (time.perf_counter_ns() - t) / 1e6
                    match = re.search(
                        r"- cutpart: .*?WT=ok NM=0 B=0 .*?vol=([-+.e0-9]+)", text
                    )
                    if not match:
                        raise ValueError(text[:180])
                    v = float(match[1])
                    mem = rss(s)
                else:
                    v, mem = blender(f'result=edit("{mode}")')
                    ms = (time.perf_counter_ns() - t) / 1e6
                m["rss"] = mem
                m["v"] = v
                if abs(v - ref) > max(0.00051, ref * 0.0001):
                    raise ValueError("volume")
                if j:
                    m["ms"].append(round(ms, 4))
            except Exception as e:
                m["errors"].append(str(e))
    print(json.dumps(row), flush=True)
for p in (s, b):
    p.stdin.close()
    p.wait()
