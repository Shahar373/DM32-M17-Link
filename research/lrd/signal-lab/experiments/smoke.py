#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""A look in 20 seconds: a real Hebrew message and a position go through the whole exchange, near the proposal's limit, and one far below it. SIMULATION."""
import time
import numpy as np
import common  # noqa: F401
from lrd import exchange as E, packet as P

MSG = "שינוי בתוכנית: לא עולים היום להר בגלל הסערה. נשארים ליד הבקתה ויוצאים מחר עם אור ראשון. אל תדאגו לנו."
if __name__ == "__main__":
    t, bad = time.time(), 0
    b, pos = P.pack_text(MSG, 7), P.pack_position(P.Position(31.76831, 35.21371, 780, 60, 12, 8))
    P60 = E.radio_plans(60)
    for what, info, p, c, want in (("text, radio-sized receiver", b, P60[b.size + 24], 22., True), ("position, radio-sized receiver", pos, P60[96], 18.5, True), ("text, IQ receiver", b, E.plan(b.size + 24, 1, 60, 32, 64), 21., True),
                                   ("text, spread fallback", b, E.linear_plan(b.size + 24), 33., True), ("text, far too weak", b, P60[b.size + 24], 12., False)):
        x = E.exchange(p, E.World(c), 42, "iq" if "IQ" in what else "remod", info=info)
        ok = np.isfinite(x["confirmed_at"])
        bad += ok != want or x["wrong"] or x["false_confirm"]
        print(f"{what:32} {b.size + 24 if 'text' in what else 96} bits at {c} dB-Hz: " + (f"delivered after {x['delivered_at']:.1f} s, confirmed after {x['confirmed_at']:.1f} s" if ok else "not confirmed, and says so"))
    print("text back:", P.unpack_text(b)["text"] == MSG, "| position back:", P.unpack_position(pos))
    print(f"{'PASS' if not bad else 'FAIL'}, {time.time() - t:.0f} s")
    raise SystemExit(bool(bad))
