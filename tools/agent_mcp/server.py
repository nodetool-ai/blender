# SPDX-License-Identifier: GPL-2.0-or-later
"""Trusted local sessions only. execute grants arbitrary code execution."""

import atexit
import base64
import json
import os
import subprocess
import threading
from pathlib import Path

from mcp.server.fastmcp import FastMCP, Image

app = FastMCP("Blender Studio", log_level="WARNING")
lock = threading.Lock()
worker = None


def call(op, **args):
    global worker
    with lock:
        if worker is None:
            worker = subprocess.Popen(
                [
                    os.getenv("BLENDER", "blender"),
                    "--background",
                    "--factory-startup",
                    "--disable-autoexec",
                    "--python-exit-code",
                    "1",
                    "--python",
                    str(Path(__file__).with_name("worker.py").resolve()),
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                errors="replace",
            )
        if worker.poll() is not None:
            raise RuntimeError("Blender exited. Restart MCP to start a new session.")
        worker.stdin.write(json.dumps(dict(op=op, **args)) + "\n")
        worker.stdin.flush()
        for line in worker.stdout:
            if line.startswith("@agent@"):
                response = json.loads(line[7:])
                if "error" in response:
                    raise RuntimeError(response["error"])
                return response
        raise RuntimeError("Blender stopped before replying. Session lost.")


@atexit.register
def close():
    if worker and worker.poll() is None:
        worker.stdin.close()
        try:
            worker.wait(timeout=5)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait()


@app.tool()
def execute(code: str, revision: int | None = None) -> dict:
    """Run trusted unrestricted Blender Python in one batch. bpy is available.
    With optional manifold3d, batch solid cuts via: from solids import box,cylinder
    result=box(6,4,1).cut(cylinder(.3,2),[(-1,0,0),(1,0,0)]).commit("Plate")
    Assign JSON data to result. Variables persist. Errors can leave partial edits."""
    return call("execute", code=code, revision=revision)


@app.tool()
def inspect_scene(name: str = "", offset: int = 0, limit: int = 50) -> dict:
    """Read scene revision and object transforms. Supply name for one object."""
    return call("inspect", name=name, offset=offset, limit=limit)


@app.tool()
def preview(width: int = 384, samples: int = 1) -> Image:
    """Render the active camera with Cycles CPU. Keep the scene aspect ratio."""
    return Image(
        data=base64.b64decode(call("preview", width=width, samples=samples)["png"]),
        format="png",
    )


@app.tool()
def save_blend(filename: str, revision: int | None = None) -> dict:
    """Save an editable project under a new .blend filename in BLENDER_OUTPUT."""
    return call("save", filename=filename, revision=revision)


if __name__ == "__main__":
    app.run()
