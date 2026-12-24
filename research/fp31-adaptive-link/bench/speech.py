#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Speech through codec, frame, noise and the radio's own receive chain (SIMULATION); STOI against the uncoded clip. STOI is a machine index,
not intelligibility: it ranks loss patterns within one codec and is weak between codecs. -> results/speech_channel.csv, speech_loss.csv"""
import csv, sys, zlib
from multiprocessing import Pool
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import alink  # noqa: E402,F401
from alink import HERE, phy as P, speech as S  # noqa: E402
from alink.frames import FRAMES  # noqa: E402
from hdlab import hdproto as H  # noqa: E402

KEYS = ("std", "hd", "mbe24x2", "mbe24r3", "c16x2")


def channel(a):
    key, c, dop, i, seed = a
    name, lang, x = S.clips()[i]
    fr = S.encode(S.CODEC[key], x)
    f = FRAMES[key]
    v = np.unpackbits(fr, axis=1)[:, :f.voice]
    sig = np.zeros((len(v), f.sig), np.uint8)
    sig[:, :4] = [H.ibits(j % 10, 4) for j in range(len(v))]
    s = np.concatenate([np.tile([3., -3.], 96), P.frames_symbols(key, v, sig), np.tile(H.sync_symbols("eot"), 24)])
    ch = np.random.default_rng([seed, i, int(c * 10), int(dop)])
    rec, _ = P.run(P.signal(s, c, ch, doppler=dop), [key], *((5, 0) if key in ("std", "hd") else (25, 12)))
    got, lost = np.zeros_like(v), np.ones(len(v), bool)
    for r in rec:
        t = (r["t"] / 1e6 - 1 - P.LEAD_S - 192 / 4800 - P.delay()) / .04
        j = round(t)
        if 0 <= j < len(v) and abs(t - j) < .1 and r["chosen"] >= 0:
            u = np.unpackbits(r["bits"])
            if key == "std":
                b = u[16:144]
            elif key == "hd":                         # its 14 uncoded bits come from the hard symbols
                y = r["soft"].astype(float) / 32
                b = f.decode_llr(__import__("alink.frames", fromlist=["x"]).levels_to_llr(y[None, 8:], False))[0][0]
                o, n = f.scheme._order(), 14
                b[o[:-n]] = u[16:16 + 162]
            else:
                b = u[16:16 + f.voice]
            got[j], lost[j] = b, False
    pad = np.zeros((len(v), fr.shape[1] * 8), np.uint8)
    pad[:, :f.voice] = got
    y = S.decode(S.CODEC[key], np.packbits(pad, 1), lost)
    return (key, c, dop, lang), (S.score(S.CODEC[key], x, y), lost.mean())


def loss(a):
    codec, p, burst, i, seed = a
    name, lang, x = S.clips()[i]
    fr = S.encode(codec, x)
    g = np.random.default_rng([seed, i, int(p * 1000), burst])          # the same frames are lost for every codec
    lost = np.zeros(len(fr), bool)
    for j in np.flatnonzero(g.random(len(fr)) < (0 if not p else p / burst / (1 - p + p / burst))):
        lost[j:j + burst] = True
    return (codec, p, burst, lang), (S.score(codec, x, S.decode(codec, fr, lost)), lost.mean())


def save(name, head, res):
    acc = {}
    for k, v in res:
        acc.setdefault(k, []).append(v)
    with open(HERE / "results" / name, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow([*head, "language", "clips_x_seeds", "stoi_mean", "stoi_sd", "frames_lost"])
        for k in sorted(acc):
            v = np.array(acc[k])
            w.writerow([*k, len(v), round(v[:, 0].mean(), 3), round(v[:, 0].std(), 3), round(v[:, 1].mean(), 3)])


if __name__ == "__main__":
    n = range(len(S.clips()))
    with Pool(4) as p:
        save("speech_channel.csv", ["format", "cn0_dbhz", "doppler_hz"], p.map(channel, [(k, c, d, i, s) for k in KEYS for c, d in
             [(c, 0) for c in (42, 43, 44, 45, 46, 47, 48, 60)] + [(c, 4) for c in (46, 50, 54, 58)] for i in n for s in range(2)], chunksize=4))
        save("speech_loss.csv", ["codec", "loss", "burst_frames"], p.map(loss, [(k, q, b, i, s) for k in sorted(set(S.CODEC.values())) for q in (0, .02, .05, .1, .15, .2, .3, .5)
             for b in (1, 5) for i in n for s in range(2)], chunksize=4))
