# SPDX-License-Identifier: GPL-2.0-or-later
import json
import statistics

import numpy as np

rows = [json.loads(l) for l in open("run/edits")]
keys = ["Sculta", "FAST", "EXACT", "Manifold"]


def good(r, k):
    return r["valid_input"] and len(r[k]["ms"]) == 3 and not r[k]["errors"]


valid = [r for r in rows if all(good(r, k) for k in keys)]
print(len(valid))
for k in keys:
    print(
        k,
        "fails",
        [(r["name"][:3], str(r[k]["errors"])[:38]) for r in rows if not good(r, k)],
        "maxrss",
        max(r[k].get("rss", 0) for r in rows),
    )
    for a in [valid, [r for r in valid if r["faces"] >= 1000]]:
        values = [statistics.median(r[k]["ms"]) for r in a]
        print(
            len(a),
            np.percentile(values, [50, 95]),
            sum(
                statistics.median(r[k]["ms"])
                == min(statistics.median(r[l]["ms"]) for l in keys)
                for r in a
            ),
        )
