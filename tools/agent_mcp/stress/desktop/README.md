# Upstream desktop versus persistent headless Blender MCP

Linux, Blender 4.3.2, Python MCP SDK 1.29.0, upstream ahujasid/blender-mcp
4cae3ff6fd797c89a04a954a27f837d7dbcebc78 (2.6.7). Unmodified desktop add-on
and real stdio server on Xvfb 1024x768 with software graphics, compared with
our stock headless worker. Both run the same Python payload using Blender FAST.
Use a disposable local environment. The test removes mesh objects. Never run
against a working scene or expose the unauthenticated add-on to other users.

Prepare run/ref and run/obj as in the parent README. Clone upstream as vanilla
at the revision above. Use a fresh private display, an unused localhost port
9876, and the same working directory as the parent benchmark. Install upstream
MCP dependencies in the external Python environment. In one terminal run:

    export LIBGL_ALWAYS_SOFTWARE=1 DISABLE_TELEMETRY=1 BLENDER_MCP_DISABLE_TELEMETRY=1
    blender --factory-startup --disable-autoexec -p 0 0 640 480 -P "$PWD/vanilla/addon.py"

After add-on startup run in another terminal:

    export PYTHONPATH="$PWD/vanilla/src" BLENDER_HOST=127.0.0.1
    export DISABLE_TELEMETRY=1 BLENDER_MCP_DISABLE_TELEMETRY=1
    D=blender/tools/agent_mcp/stress/desktop
    python3 "$D/van.py"
    cp "$D/report.py" run/
    python3 run/report.py

Stop Blender after the test. Back-to-back serialized requests with no LLM
think time. Desktop first, then headless, desktop idle. No-op, move and local
location read use the execution tools (20 samples after two warmups).
Mesh test uses the same normalized source and clipped volume reference as the
parent. Load outside timing. Each timed request removes the previous result,
cuts, materializes, checks edges and reports signed volume. No preview.
Three samples after one warmup, P50/P95 across per-case medians.
Arrays contain wall ms, in-script ms, and result (volume and Linux Blender
process high-water RSS KiB for cuts). Exclude invalid source 66. Both passed
99 valid cases. Median paired wall-time ratio 24.13. No attribution of the
entire gap to one factor. UI redraw, timer polling, socket and server overhead
differ. A physical GPU or irregular request spacing can change the results.

Single launch observations (seconds): desktop launch to socket 3.345, desktop
MCP initialization 0.687, first setup 0.119. Headless initialization 0.390,
setup including lazy worker launch 1.408. Excludes X server startup.
