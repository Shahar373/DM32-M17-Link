#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Symbol rates 2400..24000, 2FSK / GFSK / 4FSK: occupied bandwidth, adjacent power, raw BER and coded FER against C/N0 (SIMULATION).

Coded frame, the same for every waveform: 178 information bits + 6 tail through K = 7 rate 1/2 (368 coded bits), interleaved.
"dm32" is the HR_C7000 receive copy (8 kHz); its symbol rates above 6000 are shown only to prove the floor. Output: results/wave_grid.json
  wave_grid.py            the grid
  wave_grid.py --stress   carrier offset, clock mismatch, fading and adjacent channel for the candidate waveforms"""
import json, sys
from multiprocessing import Pool
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from hdlab import fec  # noqa: E402
from hdlab.wave import Wave, occupied, run  # noqa: E402

RATES = [2400, 4800, 7200, 9600, 14400, 19200, 24000]
BLK, INFO = 368, 184
IL, WH = fec.interleaver(BLK), fec.scramble_seq(BLK)
EBN0 = [5, 7, 8.5, 10, 11.5, 13, 15, 18]
SPACING = [6250, 12500, 20000, 25000]
CFO_BUDGET = 1300.0            # two radios, +-1.5 ppm each at 435 MHz: the occupied band may move this far


def waves():
    out = []
    for rs in RATES:
        out += [Wave(f"4FSK {rs} dev {r:g}Rs", rs, 4, r * rs, "rrc", .5) for r in (.28, .375, .5)]
        out += [Wave(f"2FSK {rs} h=1", rs, 2, rs / 2, "rrc", .5)]
        out += [Wave(f"GFSK {rs} h={h:g} BT 0.5", rs, 2, rs * h / 2, "gauss", .5) for h in (.5, 1)]
    out.append(Wave("DM32 4FSK 4800 dev 0.5Rs (chip pulse)", 4800, 4, 2400, "rrc", .2))
    out.append(Wave("DM32 4FSK 4800 wide dev 4500", 4800, 4, 4500, "rrc", .2))
    out.append(Wave("DM32 2FSK 4800 (chip pulse)", 4800, 2, 2400, "rrc", .2))
    out.append(Wave("DM32 4FSK 2400 (each symbol twice)", 4800, 4, 2400, "rrc", .2, repeat=2))
    out.append(Wave("DM32 2FSK 2400 (each symbol twice)", 4800, 2, 2400, "rrc", .2, repeat=2))
    out += [Wave(f"4FSK {rs} dev {r:g}Rs (DM32 receive ceiling)", rs, 4, r * rs, "rrc", .2) for rs in (5400, 6000, 6400) for r in (.375, .5)]
    return out


def blocks(w, cn0, rng, n, rx, ch, **k):
    u = np.concatenate([rng.integers(0, 2, (n, INFO - 6)), np.zeros((n, 6), int)], 1).astype(np.uint8)
    x = np.empty((n, BLK), np.uint8)
    x[:, IL] = fec.conv(u, fec.K7)
    L, ber = run((x ^ WH).ravel(), w, cn0, rng, rx, ch, **k)
    L = (L.reshape(n, BLK) * (1 - 2.0 * WH))[:, IL]
    return ber, float((fec.viterbi(L, fec.K7) != u).any(1).mean())


def threshold(x, y, target):
    """C/N0 where y falls to the target, log-linear between points; None if it never does."""
    y = np.maximum(np.asarray(y, float), 1e-5)
    for i in range(1, len(x)):
        if y[i] <= target < y[i - 1]:
            return round(float(x[i - 1] + (np.log(y[i - 1]) - np.log(target)) / (np.log(y[i - 1]) - np.log(y[i])) * (x[i] - x[i - 1])), 2)
    return None


def one(w):
    obw, acp, *_ = occupied(w, 20000)
    fit = next((s for s in SPACING if obw + 2 * CFO_BUDGET / 2 <= s), None)
    r = {"name": w.name, "symbol_rate": w.rs // w.repeat, "levels": w.levels, "deviation_hz": w.dev, "shape": w.shape, "param": w.param, "gross_bps": w.gross,
         "obw99_hz": round(obw), "acp_dbc_12k5": round(acp[0], 1), "acp_dbc_25k": round(acp[1], 1), "narrowest_spacing_hz": fit,
         "gross_bps_per_hz": round(w.gross / obw, 2), "rx": {}}
    for rx, ch in (("sdr", 12.5), ("dm32", 12.5), ("dm32", 25.0)):
        rng, key = np.random.default_rng(7), rx if rx == "sdr" else f"dm32_{ch:g}"
        n = 60 if w.gross < 9000 else 100
        floor = blocks(w, None, rng, n, rx, ch)
        d = {"ber_noiseless": round(floor[0], 5), "fer_noiseless": round(floor[1], 3)}
        if floor[1] < .5:
            cn = [round(10 * np.log10(w.gross) + e, 2) for e in EBN0]
            res = [blocks(w, c, rng, 250, rx, ch) for c in cn]
            d |= {"cn0": cn, "ber": [round(b, 5) for b, _ in res], "fer": [round(x, 4) for _, x in res]}
            d["cn0_ber_1e-2"] = threshold(cn, d["ber"], 1e-2)
            d["cn0_fer_10pct"] = threshold(cn, d["fer"], .1)
            if d["cn0_fer_10pct"]:
                d["ebn0_info_fer_10pct"] = round(d["cn0_fer_10pct"] - 10 * np.log10(w.gross * 178 / 368), 2)
        r["rx"][key] = d
    return r


CAND = {"M17 4FSK 4800": (Wave("a", 4800, 4, 2400, "rrc", .2), "dm32", 12.5), "2FSK 4800": (Wave("b", 4800, 2, 2400, "rrc", .2), "dm32", 12.5),
        "4FSK 7200": (Wave("c", 7200, 4, 2700, "rrc", .5), "sdr", 0), "4FSK 9600": (Wave("d", 9600, 4, 3600, "rrc", .5), "sdr", 0),
        "GFSK 9600 h=0.5": (Wave("e", 9600, 2, 2400, "gauss", .5), "sdr", 0), "4FSK 4800 (SDR receiver)": (Wave("a", 4800, 4, 2400, "rrc", .2), "sdr", 0)}


def stress(a):
    name, kind, val, cn0 = a
    w, rx, ch = CAND[name]
    k = {"cfo": {"cfo": val}, "ppm": {"ppm": val}, "skew": {"skew": val}, "doppler": {"doppler": val}, "rician": {"doppler": val, "k_db": 6}, "aci12k5": {"aci": (12500, val)},
         "aci25k": {"aci": (25000, val)}}[kind]
    ber, fer = blocks(w, cn0, np.random.default_rng(11), 500 if kind in ("doppler", "rician") else 250, rx, ch, **k)
    return {"wave": name, "rx": rx, "kind": kind, "value": val, "cn0": round(float(cn0), 2), "ber": round(ber, 5), "fer": round(fer, 4)}


if __name__ == "__main__":
    dst = HERE / "results" / "wave_grid.json"
    with Pool(4) as p:
        if "--stress" not in sys.argv:
            rows = p.map(one, waves(), chunksize=1)
            dst.write_text(json.dumps({"label": "SIMULATION", "coded_frame": "K=7 rate 1/2, 368 bits", "rows": rows}, default=float))
            for r in rows:
                q = r["rx"]
                print(f"{r['name']:38}{r['gross_bps']:7.0f} obw {r['obw99_hz']:6} acp {r['acp_dbc_12k5']:6} fit {r['narrowest_spacing_hz']}", *(
                    f"{k}: {d.get('cn0_fer_10pct')} floor {d['ber_noiseless']:.3f} |" for k, d in q.items()))
            sys.exit()
        base = {r["name"]: r for r in json.loads(dst.read_text())["rows"]}
        ref = {n: 10 * np.log10(w.gross) + 8.5 for n, (w, *_) in CAND.items()}
        jobs = [(n, "cfo", v, ref[n]) for n in CAND for v in (0, 250, 500, 750, 1000, 1500, 2000)]
        jobs += [(n, "ppm", v, ref[n]) for n in CAND for v in (0, 50, 200, 500, 1000)] + [(n, "skew", v, ref[n]) for n in CAND for v in (.05, .1, .15, .2)]
        jobs += [(n, k, v, ref[n] + e) for n in CAND for k in ("doppler", "rician") for v in (4, 40) for e in (4.5, 10.5, 16.5, 22.5)]
        jobs += [(n, k, v, ref[n] + 1.5) for n in CAND for k in ("aci12k5", "aci25k") for v in (0, 10, 20, 30, 40, 50)]
        rows = p.map(stress, jobs, chunksize=2)
    (HERE / "results" / "wave_stress.json").write_text(json.dumps({"label": "SIMULATION", "rows": rows}, default=float))
    for n in CAND:
        for k in dict.fromkeys(r["kind"] for r in rows):
            print(f"{n:26}{k:9}", *(f"{r['value']}@{r['cn0']:.0f}:{r['fer']:.2f}" for r in rows if r["wave"] == n and r["kind"] == k))
