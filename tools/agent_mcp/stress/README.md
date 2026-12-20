# Sculta 100-case stress run and Blender comparisons

Linux x86-64, Sculta 0.4.7 native and npm WASM, Blender 4.3.2,
Manifold 3.5.2, MCP SDK 1.29.0, trimesh 5.2.5. No LLM. No desktop add-on.

1. stress_matrix_100.json is the upstream suite with a hook to retain GLBs.
   99/100 passed in 30.53 s. Case 66 failed native GLB watertightness.
   Native median 10.30 ms across successful cases. Includes process startup,
   exports and optional follow-ups. Both before and after use the same release
   with different call patterns. This is not a historical version comparison.
2. edits.jsonl is a separate common-input workload. Take the mesh with most
   faces per initial GLB, center, uniformly normalize longest dimension to 10
   and cycle axes to put that dimension on X. Load once and subtract a box to
   retain x <= 0.713. Reference volume uses clipped triangle tetrahedra with
   the origin on the cut plane, so the omitted planar cap contributes zero.
   Require closed oriented edges or strict Sculta checks and volume within
   max(0.00051, 0.01% of reference). Exclude invalid source 66 across all
   paths. The Manifold path uses the raw library and prototype mesh writer.
   No planar shortcut. One warmup, three timed calls in rotating order. Cleanup
   and loading excluded. P50/P95 across 99 per-case medians in ms:
   Sculta 1.51/7.32, Blender Fast 2.91/7.03, Exact 6.53/21.07,
   Blender Manifold 2.71/8.76. RSS fields are Linux process high-water KiB,
   shared across Blender paths, excluding the bridge. No per-solver isolation.
3. builds.jsonl covers initial primitive geometry on 11 directly translatable
   multipart cases only. Compare separate Blender meshes with reuse of identical
   mesh data within a scene. One warmup and nine timed calls, rotating order.
   Compare count and aggregate volume in fixture units. No export, material,
   follow-up or placement verification. Medians of scene medians in ms:
   Sculta 0.91, unique 3.34, shared 2.48. Blender receives translated arguments.
   Neither comparison reproduces the full upstream DSL in Blender.

## Reproduce

From a fresh working directory with blender/ containing this fork, sculta/
at wrong-nebula/sculta bdf85539a2b458ba50e2acd92ec8a15d3bbc048b,
native/sculta-mcp from v0.4.7, and node_modules/sculta-3d@0.4.7 installed
locally, follow the parent README for the Blender worker and BLENDER_SOLIDS_PATH.
Install numpy, scipy, networkx, shapely, rtree, trimesh and tiktoken in the
runner environment. Use only trusted scripts. Run with assertions enabled.

    mkdir -p run/{bench/results,glb,obj,target/release}
    cp blender/tools/agent_mcp/stress/*.py run/
    cp sculta/bench/stress_matrix*.py run/bench/
    cp run/go.py run/bench/
    ln -s "$PWD/native/sculta-mcp" run/target/release/
    ln -s "$PWD/node_modules/sculta-3d/bin" run/bin
    python3 run/bench/go.py

Inspect failures before proceeding. The upstream command exits nonzero on any
failure. Verify all 100 files exist in run/glb before the separate experiments.

    python3 run/prep.py >run/ref
    python3 run/test.py >run/edits
    python3 run/stats.py
    python3 run/create.py >run/builds
