# SPDX-License-Identifier: MIT
"""Short text and position over the same traces. The robust frame's curve is results/data_frames.csv (the radio's modem, copies added softly);
FP3's data frame is the earlier study's MCS 1 curve. A message counts as delivered when every frame arrived, as confirmed when the answer did too."""
from __future__ import annotations

import csv
import functools
import json

import numpy as np

from . import HD, HERE, linkmodel as L
from .traces import STEP_S

# text: 40 Hebrew letters in UTF-8 = 80 bytes. position: the 12-byte D1 body and its 10-byte envelope
SIZES = {"text": 80, "position": 22}
TRIES = 4
SLIP = .03                                      # tries that find no lock or lose it, at any strength (data_frames.csv, 4 copies, >= 44 dB-Hz: 7 of 240)
GAIN = 5.2                                      # n equal copies are worth 5.2 log10(n) dB (fitted, checked in tests)


@functools.cache
def _curve(which):
    if which == "robust":
        with open(HERE / "results" / "data_frames.csv") as f:
            t = np.array([(float(r["cn0_dbhz"]), float(r["frame_right"])) for r in csv.DictReader(f) if r["copies"] == "1"])
    else:
        rows = json.loads((HD / "results" / "data_fer.json").read_text())["rows"]
        t = np.array(sorted((r["cn0"], 1 - r["fer"]) for r in rows if r["frame"] == which and r["doppler"] == 0))
    if which == "robust":
        t = t[t[:, 0] <= 45]                    # above this only lost locks are left; SLIP stands for them
    p = np.clip(L._iso(t[:, 1]), 1e-4, .9995)
    return np.concatenate([[30], t[:, 0], [50]]), np.concatenate([[-9.2], np.log(p / (1 - p)), [9.]])


def p_frame(which, c):
    x, y = _curve(which)
    return 1 / (1 + np.exp(-np.interp(c, x, y)))


def combined(cs):
    """Levels of the copies (axis 0) -> the single-copy level that is as good."""
    return GAIN * np.log10(np.sum(10 ** (np.asarray(cs) / GAIN), axis=0))


def _level(c_sub, at, n, family):
    a = round(at / STEP_S)
    return L.frame_levels(c_sub[a:a + n * L.SUB], family)[1]


def deliver(tr, t, way, kind, how, r):
    """-> (delivered, confirmed, seconds to delivery). how: "robust" 7-byte frames, four copies a try, soft values kept between tries;
    "fp3" 18-byte MCS 1 frames behind a header, only missing frames sent again."""
    fwd, back = (tr.ab, tr.ba) if way == 0 else (tr.ba, tr.ab)
    size = 7 if how == "robust" else 18
    n = -(-SIZES[kind] // size)
    have, soft, done, t0 = np.zeros(n, bool), [], None, t
    luck = r.uniform(size=(TRIES, n + 4))
    for k in range(TRIES):
        if t + 6 > fwd.size * STEP_S:
            break
        if how == "robust":
            if luck[k, n + 2] >= SLIP:
                soft.extend(_level(fwd, t + .12, 4 * n, "two").reshape(4, n))
            if soft:
                have |= luck[0, :n] < p_frame("robust", combined(soft))         # one draw: copies are not new chances
            t += .12 + 4 * n * .04
            back_ok = luck[k, n] < p_frame("robust", combined(_level(back, t + .2, 4, "two")))
            wait = .2 + .12 + .16
        else:
            todo = np.flatnonzero(~have) if done is None else np.arange(1)
            if luck[k, n] < p_frame("header_x2", _level(fwd, t + .04, 2, "four").mean()):
                have[todo] |= luck[k, todo] < p_frame("mcs1", _level(fwd, t + .12, len(todo), "four"))
            t += .12 + len(todo) * .04
            back_ok = luck[k, n + 1] < p_frame("header_x2", _level(back, t + .24, 2, "four").mean())
            wait = .2 + .12
        if have.all() and done is None:
            done = t - t0
        t += wait
        if done is not None and back_ok:
            return True, True, done
        t += .5
    return done is not None, False, done if done is not None else np.nan
