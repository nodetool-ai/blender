# Persistent Blender MCP

This standalone experiment uses stock Blender and the official Python MCP SDK.
No Blender build or add-on is required. Tested on Linux x86-64 with Blender
4.3.2 and Python 3.12. Install the SDK in the external Python environment.

    python3 -m venv .venv
    .venv/bin/pip install mcp==1.29.0 "Pillow>=10.1"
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

## Accelerated solid modeling

Install manifold3d 3.5.2 for Blender's embedded Python ABI. This example
uses the Linux Blender 4.3.2 distro build with Python 3.13 and bundled NumPy.
Check sys.version in your Blender first. Set BLENDER_SOLIDS_PATH in the MCP
client environment to that absolute package directory.

    python3 -m pip install --target /tmp/m313 --only-binary=:all: --python-version 3.13 --no-deps manifold3d==3.5.2

In execute, request a batch explicitly. Existing bpy scripts are unaffected.

```python
from solids import box, cylinder
plate = box(10, 10, .5)
plate.cut(cylinder(.15, 1), [(i%10-4.5, i//10-4.5, 0) for i in range(100)])
result = plate.commit("Plate")
```

Centered Z-aligned prisms accumulate translated cuts until commit. If all
cutters span the full thickness, subtract cross sections and extrude once.
Otherwise batch all differences in Manifold 3D. Set force_3d=True on commit
to disable the optimization. Each commit creates a new editable triangle mesh
using bulk arrays and checks oriented edges and volume after conversion.
The Python recipe remains in memory only. Saved projects contain baked meshes,
without a parametric modifier stack. Arbitrary meshes and angled cuts are
outside this API. Use regular bpy for those.

To reproduce the warm comparison with native Sculta 0.4.7 and the fixtures at
wrong-nebula/sculta bdf85539a2b458ba50e2acd92ec8a15d3bbc048b:

    BLENDER_SOLIDS_PATH=/tmp/m313 python3 compare.py /absolute/path/sculta-mcp /path/to/sculta

Both MCP sessions persist. Each sample times one SDK call, rotating order,
one warmup plus nine trials. Blender clears the previous test object and
creates a fresh editable mesh. Sculta runs its original scripts in strict mode.
The saved JSON lines include medians and all measured latencies in ms.
Checks use polygonal volume and Euler characteristic assuming one connected
closed surface, plus Sculta's reported topology. No inference, startup,
preview or disk IO is timed. The milling case includes partial-depth slots,
so auto and forced 3D use the same path. The final flange is saved and
reopened in a separate Blender process to check mesh topology.

## Visual checks

The worker blocks on stdin between commands. There is no UI timer. A normal
edit or inspection skips rendering and mesh analysis. Pillow runs in the MCP
server only for labeled sheets. Use these MCP calls as needed.

```python
preview(mode="diagnostics", target="Plate", width=768)
preview(mode="clay", view="quad", width=768)
preview(mode="orientation", view="front", target="Plate", samples=4)
inspect_scene(name="Plate", geometry=True)
```

Diagnostics combines clay shading, triangulated wire, face orientation
(blue front, red back) and relative depth (near white) from a single angle.
Quad combines iso, front, right and top for a single pass. Choose clay,
wire, orientation or depth individually for a square image. Sheets need an
even width of 384 to 2048. Each sheet uses four CPU renders in one MCP call.

Auto-framing uses the visible evaluated mesh objects in the current view
layer, or one named mesh. Curves, unrealized instances and volumes are
omitted. A temporary scene holds mesh copies and a camera, then gets
removed even on errors. Render handlers can still run. The ordinary camera
preview remains available for full scenes. Red can be intentional on open
surfaces. Check the named mesh's geometry report for boundary edges
(included in non-manifold edges) and inconsistent winding on shared edges.
These checks do not detect self-intersections.

Run `python3 test_diagnostics.py` for MCP image, topology, cleanup and
latency checks. Set BLENDER_SOLIDS_PATH as above to include the perforated
plate test. Sheet timing uses a beveled cube, one warmup, five calls and
includes image assembly and transport. No model is involved.
