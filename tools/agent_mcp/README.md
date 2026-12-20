# Persistent Blender MCP

This standalone experiment uses stock Blender and the official Python MCP SDK.
No Blender build or add-on is required. Tested on Linux x86-64 with Blender
4.3.2 and Python 3.12. Install the SDK in the external Python environment.

    python3 -m venv .venv
    .venv/bin/pip install mcp==1.29.0
    .venv/bin/python bench.py

Example stdio client configuration (replace all paths, create output directory first)

```json
{"mcpServers":{"blender":{
  "command":"/absolute/path/.venv/bin/python",
  "args":["/absolute/path/server.py"],
  "env":{"BLENDER":"/usr/bin/blender","BLENDER_OUTPUT":"/absolute/path/output"}
}}}
```

**Only use with trusted scripts in an isolated environment.** execute runs arbitrary
Python with the worker's permissions, including file and network access. The output
folder and autoexec flag do not sandbox scripts. No timeout or rollback. Terminating
the server loses unsaved edits. A hung script may require killing Blender.

The first tool starts one background process with factory defaults. Requests run
serially on Blender's main thread. Batch edits in execute, use bpy.data where
possible and assign JSON-compatible data to result. Python variables persist.
An example script for execute is

```python
hero = bpy.data.objects["Cube"]
hero.modifiers.new("Round", "BEVEL").width = 0.16
result = {"name": hero.name}
```

Call preview for a PNG of the active camera. Then execute
`hero.location.x += 1`, inspect_scene with name Cube and save_blend with
filename hero.blend. Existing files are refused. Each accepted execution
attempt advances revision, including errors. Pass revision to reject stale
edits. Inspect reports local transforms. Preview uses one Cycles CPU sample
at width 384 by default and temporarily changes render settings. Complex
scenes, compositing and handlers can add substantial latency or side effects.

bench.py exercises the actual stdio client, rejects stale writes and duplicate
saves, checks previews, and reopens the project in another Blender process.
It translates Sculta's plate20_batch and plate100_batch into one combined
32-sided cutter mesh per plate. Each timed tool call creates operands, evaluates
one Boolean modifier, checks edge incidence, winding, genus and volume, and
removes the test objects. Scripts are defined once before timing. The solver names
are specific to Blender 4.3.2. The benchmark prints valid counts out of eight
and medians in milliseconds (first Boolean attempt excluded). Only compare
timings for valid runs. Cold inspection includes worker launch after MCP
initialization. Preview times include PNG transfer. No inference time included.
