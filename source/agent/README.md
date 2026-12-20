# Blender Agent: native geometry experiment

This is a proof of concept for calling Blender's C++ geometry algorithms without
starting the Blender application. There are two native backends sharing a
command protocol and GLB writer.

- **`blender-agent-lite`** (recommended): links Blender's low-level `blenlib`
  and uses exact, GMP-backed Boolean operations on `IMeshArena`. There is no
  BKE scene database, RNA initialization, Python, window manager or GPU runtime.
  The shared immutable geometry retains exact rational coordinates across edits.
- **`blender-agent`**: calls Blender's higher-level GEO and BKE APIs on detached
  mesh IDs. It supports Blender's Manifold, Exact and Float solvers when built
  with the corresponding dependencies.
- **`blender-agent-kernel`**: a direct exact-Boolean benchmark, with prebuilt
  non-overlapping operands and self-intersection handling disabled.

**Status:** experimental, opt-in. The mesh-only executable and benchmark were
compiled, linked and exercised end-to-end on Linux x86-64. The BKE variant
compiled as separate translation units, but its full build hit a missing EGL
development header in the transitive GHOST dependency. The mesh-only runtime
avoids this dependency entirely. Neither is yet a hardened production service
or a thread-safe multiwriter engine. All requests are serialized on the calling thread, while Blender's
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
cmake --build ../build-agent --target blender-agent-lite blender-agent-kernel --parallel 4
```

The build deliberately forbids embedded Python for this target. Blender still
uses its regular code generators during compilation.

## Native runtime

```sh
../build-agent/bin/blender-agent-lite --demo /tmp/plate.glb exact
../build-agent/bin/blender-agent-lite --benchmark exact 7
../build-agent/bin/blender-agent-kernel 7
node source/agent/smoke.mjs ../build-agent/bin/blender-agent-lite exact
node source/agent/rpc_bench.mjs ../build-agent/bin/blender-agent-lite exact
```

The benchmark uses a fixed 80×40×6 plate with 1, 20, and 100 non-overlapping
polygonal cylinder cutters (32 segments, radius 1, height 10). All placements
are centered and Z-up. The kernel
probe measures only the native Boolean call, with operands already constructed.
The lite backend includes conversion from committed meshes into the Boolean
arena and uses self-intersection handling. Both perform one warmup before timing seven
independent verified runs by default. The benchmark
checks edge incidence and analytic polygonal volume (not the area of an ideal
circle). Compare against Sculta only using identical tessellation, placements,
solver assumptions and measurement boundaries. Inspect reports signed volume,
bounds, counts and edge incidence; it does not certify geometric manifoldness
or absence of self intersections.

GLB export is currently a single triangle mesh with Y-up coordinates and a
translation. It intentionally excludes materials, normals, textures, animation,
modifiers and metadata. No Blender file IO or export operators are needed.

## MCP stdio

Configure the command as the absolute path to `blender-agent-lite`, with
arguments `["--mcp", "exact"]`. To allow export, append
`["--output-dir", "/absolute/existing/output/directory"]`. The prototype supports JSON-RPC newline-delimited
messages using MCP protocol version 2024-11-05.

Tools: `eval` (batch edits), `inspect` (scene or part), `tx` (undo or reset),
and optionally `export` (one named part to a new GLB file in the configured
directory).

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
The export tool only accepts a basename ending in `.glb`; it checks for
existing files and rejects path traversal. The output directory must be
controlled by the local caller. This is a local prototype, not a race-hardened
filesystem sandbox.

## Initial measured results

Linux x86-64, GCC 14.2, AMD EPYC 9V74, Blender commit
`ebe40534b2222cb99c8f802753f13d01726d5d79`.
The actual build graph for the lite target had 186 Ninja commands, compared to
4,380 for the BKE-based target during this experiment. Lite links TBB and
standard runtime shared libraries (GMP is static); no GPU or Python shared
libraries appear in `ldd`. The stripped binary was approximately 3.2 MB, not
including TBB and system libraries.

| Holes | Direct exact kernel median | Lite backend median |
| ---: | ---: | ---: |
| 1 | 9.91 ms | 16.61 ms |
| 20 | 127.16 ms | 221.27 ms |
| 100 | 935.76 ms | 1361.77 ms |

All benchmark outputs passed edge incidence and polygonal volume checks.
One local stdio run measured startup to initialize at 14.81 ms, ping
P50 0.031 ms / P95 0.089 ms, box evaluation P50 0.057 ms / P95 0.120 ms, and
inspection P50 0.041 ms / P95 0.085 ms (100 samples, 10 warmups).
These are diagnostic results from one environment. LLM inference, network
latency, export, and Sculta are not included. Raw samples are under
`results/`.

## Next experiments

- Measure peak RSS and comparisons against matched Sculta workloads.
- Add a direct Manifold backend at the same low level to reduce Boolean latency.
- Continue the higher-level GEO/BKE route for Bevel, UVs and modifiers when needed; keep the exact mesh backend independent.
- Benchmark independent geometry operations under sanitizers before enabling
  concurrent evaluation; removing UI polling does not ensure thread safety.
- Add scene/batch export, resource/time budgets, revision-aware mesh patches,
  more modeling verbs and structured diagnostics.
- Integrate with NodeTool's Model3D IDs and editing operations via a worker
  backend. Avoid a GLB round trip for every transform by sharing mesh buffers.

## Sculta comparison

Use the native Linux x86-64 sculta-mcp v0.4.7 release from
https://github.com/wrong-nebula/sculta/releases/tag/v0.4.7 and check out
wrong-nebula/sculta at bdf85539a2b458ba50e2acd92ec8a15d3bbc048b for fixtures.

```sh
node source/agent/sculta_bench.mjs ../build-agent/bin/blender-agent-lite /path/to/sculta-mcp /path/to/sculta-checkout
```

This uses Sculta's bench/csg/plate20_batch.sculta and plate100_batch.sculta
unchanged and translates them into equivalent native JSON batches with 32-sided
cutters. Each sample starts a fresh worker and times one local stdio eval from
writing the prebuilt frame through reading the reply after initialization.
Excludes startup, client validation, export and inference. Includes server
parsing, modeling and built-in checks. Each engine has one warmup and seven
measured attempts with alternating order. Check closed edges, genus (assuming
one connected surface), and polygonal volume within the printed precision.
No median is reported for a workload with any measured failure. Request lengths
include JSON-RPC framing. Results compare complete tool calls, not isolated
solvers or Python overhead. See results/sculta-linux-x64.jsonl.
