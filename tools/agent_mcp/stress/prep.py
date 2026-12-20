# SPDX-License-Identifier: GPL-2.0-or-later
import json
import pathlib

import numpy as np
import trimesh as t

for f in sorted(pathlib.Path("run/glb").glob("*.glb")):
    m = max(t.load_scene(f).dump(), key=lambda g: len(g.faces))
    m.merge_vertices(merge_tex=True, merge_norm=True)
    m.apply_translation(-m.bounds.mean(0))
    m.apply_scale(10 / m.extents.max())
    ax = int(m.extents.argmax())
    m.vertices = np.roll(m.vertices, -ax, axis=1)
    m.export(
        f"run/obj/{f.stem}.obj",
        include_texture=False,
        include_normals=False,
        include_color=False,
    )
    m.apply_translation([-0.713, 0, 0])
    cut = m.slice_plane([0, 0, 0], [-1, 0, 0])
    print(
        json.dumps(
            [
                f.stem,
                m.volume,
                np.linalg.det(cut.triangles).sum() / 6,
                len(m.faces),
                bool(m.is_volume),
            ]
        ),
        flush=True,
    )
