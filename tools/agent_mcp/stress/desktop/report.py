# SPDX-License-Identifier: GPL-2.0-or-later
import json
from pathlib import Path

import numpy as np


def read(mode):
    rows = [
        json.loads(line)
        for line in (Path(__file__).parent / (mode + ".jsonl")).read_text().splitlines()
    ]
    assert len(rows) == 103
    for row in rows[:3]:
        print(
            mode, row["name"], np.percentile([x[0] for x in row["samples"]], [50, 95])
        )
    good = {}
    for row in rows[3:]:
        if not row["valid"] or any(isinstance(x, str) for x in row["samples"]):
            print("Excluded", mode, row["name"])
            continue
        good[row["name"]] = np.median([x[:2] for x in row["samples"]], axis=0)
    print(
        mode,
        "peak RSS KiB",
        max(x[2][1] for r in rows[3:] for x in r["samples"] if isinstance(x, list)),
    )
    return good


v, h = read("vanilla"), read("headless")
common = sorted(v.keys() & h.keys())
print("paired", len(common))
for d in [v, h]:
    a = np.array([d[k] for k in common])
    print(
        "wall and inner P50/P95",
        np.percentile(a, [50, 95], axis=0),
        "sum",
        sum(a[:, 0]),
    )
print("median paired speedup", np.median([v[k][0] / h[k][0] for k in common]))
