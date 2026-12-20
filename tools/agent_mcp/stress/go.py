# SPDX-License-Identifier: GPL-2.0-or-later
import json
import shutil
from pathlib import Path

import stress_matrix_100 as m


def run(cmd, calls, log_path=None):
    out = m.stress(cmd, calls, log_path)
    if log_path:
        shutil.copy(
            log_path.parent / "after.glb", m.WT_ROOT / "glb" / (log_path.stem + ".glb")
        )
    return out


m.stress = m.run_mcp
m.run_mcp = run
Path("run/cases.json").write_text(
    json.dumps([vars(c) for c in m.build_base_20() + m.build_extra_80()])
)
m.main()
