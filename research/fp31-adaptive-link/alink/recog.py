# SPDX-License-Identifier: MIT
"""Late entry without a header: which accepted frames are enough to say in which mode a transmission is."""
from __future__ import annotations

import numpy as np

FRAME_US = 40000


def positions(rec):
    """The 4-bit place in the ten-frame record that each accepted frame claims."""
    return rec["bits"][:, 0] >> 4


def first(rec, need, count=True, window=12, period=10):
    """-> (format, seconds) of the first decision, or None. `need` accepted frames of one format within `window` frames.
    count: their places in the record must also advance as fast as the clock, and be possible places."""
    if need == 1 and not count:
        a = np.flatnonzero(rec["chosen"] >= 0)
        return (int(rec["chosen"][a[0]]), rec["t"][a[0]] / 1e6 - 1) if len(a) else None
    p, seen = positions(rec), []
    for r, q in zip(rec, p):
        if r["chosen"] < 0 or (count and q >= period):
            continue
        t = int(r["t"])
        f = t / FRAME_US
        # seen: the frames in the window; those that agree with this one vote
        seen = [s for s in seen if f - s[1] <= window]
        votes = 1
        for c, g, u in seen:
            n = round(f - g)
            votes += c == r["chosen"] and n > 0 and abs(f - g - n) < .1 and (not count or (int(q) - int(u) - n) % period == 0)
        if votes >= need:
            return int(r["chosen"]), t / 1e6 - 1
        seen.append((int(r["chosen"]), f, int(q)))
    return None
