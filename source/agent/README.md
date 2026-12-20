# Blender Agent: native geometry experiment

This is a proof of concept for calling Blender's C++ geometry algorithms without
starting the Blender application. The executable has its own entry point, owns
detached meshes, and never invokes the window manager, editor operators, Python
or a scene dependency graph. Meshes are released through Blender's ID allocator.

**Status:** experimental, opt-in. The initial link still pulls in much of the
Blender kernel's transitive dependency graph (including UI-related libraries).
The objective is to measure it first and then strip dependencies. This is not
yet a small independently packaged geometry library or a thread-safe multiwriter
engine. All requests are serialized on the calling thread, while Blender's
individual native algorithms retain their internal parallelism.

## Build

Start from a full Blender source checkout. Follow Blender's [build
instructions](https://developer.blender.org/docs/handbook/building_blender/)
for compiler and precompiled libraries. The GitHub fork may not host the
original LFS objects. On Linux the upstream source assets can be fetched with:

```sh
git lfs install --local
git -c lfs.url=https://projects.blender.org/blender/blender.git/info/lfs lfs pull
git submodule update --init --checkout lib/linux_x64
(cd lib/linux_x64 && git lfs install --local && git lfs pull)
```

The prototype is a separate build target. Normal builds retain their defaults.

```sh
cmake -S . -B ../build-agent -G Ninja \
  -C build_files/cmake/config/blender_lite.cmake \
  -D WITH_HEADLESS=ON -D WITH_PYTHON=OFF -D WITH_PYTHON_INSTALL=OFF \
  -D WITH_AGENT_RUNTIME=ON -D WITH_MANIFOLD=ON -D WITH_GMP=ON \
  -D WITH_GHOST_WAYLAND=OFF -D WITH_GHOST_X11=OFF \
  -D WITH_BUILDINFO=OFF -D WITH_GTESTS=OFF
cmake --build ../build-agent --target blender-agent --parallel 4
```

The build deliberately forbids embedded Python for this target. Blender still
uses its regular code generators during compilation.

## Native runtime

```sh
../build-agent/bin/blender-agent --demo /tmp/plate.glb manifold
../build-agent/bin/blender-agent --benchmark manifold 7
../build-agent/bin/blender-agent --benchmark exact 7
node source/agent/smoke.mjs ../build-agent/bin/blender-agent
```

The benchmark uses a fixed 80×40×6 plate with 1, 20, and 100 non-overlapping
polygonal cylinder cutters (32 segments, radius 1, height 10). All placements
are centered and Z-up. Timings cover only the native Boolean call, with operands
already constructed, one warmup, and independent verified runs. The benchmark
checks edge incidence and analytic polygonal volume (not the area of an ideal
circle). Compare against Sculta only using identical tessellation, placements,
solver assumptions and measurement boundaries. Inspect reports signed volume,
bounds, counts and edge incidence; it does not certify geometric manifoldness
or absence of self intersections.

GLB export is currently a single triangle mesh with Y-up coordinates and a
translation. It intentionally excludes materials, normals, textures, animation,
modifiers and metadata. No Blender file IO or export operators are needed.

## MCP stdio

Configure the command as the absolute path to the executable, with arguments
`["--mcp", "manifold"]`. The prototype supports JSON-RPC newline-delimited
messages using MCP protocol version 2024-11-05.

Tools: `eval` (batch edits), `inspect` (scene or part), `tx` (undo or reset).

An example argument object for `eval`:

```json
{
  "base_revision": 0,
  "operations": [
    {"op":"box","id":"plate","size":[80,40,6]},
    {"op":"cylinder","id":"bit","radius":3,"height":10,"segments":64},
    {"op":"instance","id":"left","source":"bit","at":[-20,0,0]},
    {"op":"instance","id":"right","source":"bit","at":[20,0,0]},
    {"op":"difference","id":"plate","base":"plate","cutters":["left","right"]},
    {"op":"remove","id":"bit"},
    {"op":"remove","id":"left"},
    {"op":"remove","id":"right"}
  ]
}
```

The entire edit commits only after validation; undo keeps the last 16 snapshots
by sharing immutable mesh references. Names are stable within the session.
Agents may use the optional base revision to detect stale edits. JSON batches
are the first version of the modeling IR; a compact DSL can compile to them.
Export is CLI-only in this milestone; no agent-controlled filesystem paths.

## Next experiments

- Measure startup, peak RSS, library dependency closure and end-to-end RPC.
- Replace large ID type and kernel dependency registrations with a supported
  mesh-only initialization path. Audit and test each removal.
- Benchmark independent geometry operations under sanitizers before enabling
  concurrent evaluation; removing UI polling does not ensure thread safety.
- Add batch export with a confined output directory, resource/time budgets,
  revision-aware mesh patches, more modeling verbs and structured diagnostics.
- Integrate with NodeTool's Model3D IDs and editing operations via a worker
  backend. Avoid a GLB round trip for every transform by sharing mesh buffers.
