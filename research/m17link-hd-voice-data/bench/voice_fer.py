#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""HD LIVE framings against today's M17 voice frame: errors against C/N0 (SIMULATION, ideal timing, both receiver models).
Transmit pulse: the DM32 chip's (root raised cosine 0.2). Output: results/voice_fer.json"""
import json, sys
from multiprocessing import Pool
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from hdlab.voiceframe import SCHEMES  # noqa: E402
from hdlab.wave import Wave, run  # noqa: E402

W = Wave("DM32 4FSK 4800", 4800, 4, 2400, "rrc", 0.2)
N, CN0 = 1000, [39, 41, 42, 43, 44, 45, 46, 48]


def job(a):
    name, rx, cn0, dop = a
    s, r = SCHEMES[name], np.random.default_rng(int(cn0 * 10) + int(dop))
    n = N if not dop else 2 * N
    v, g = r.integers(0, 2, (n, s.voice)).astype(np.uint8), r.integers(0, 2, (n, s.sig)).astype(np.uint8)
    L, ber = run(s.encode(v, g).ravel(), W, cn0, r, rx, doppler=dop)
    v2, g2, e = s.decode(L.reshape(n, 368))
    bad = v2 != v
    cb = s.codec_bits
    u = getattr(s, "unc_each", 7 if name == "imbe_p25" else 0)
    o = np.asarray(getattr(s, "order", ()) or range(cb))[:cb - u]
    prot = np.concatenate([o, cb + o])
    fer = bad[:, prot].any(1)
    return {"scheme": name, "rx": rx, "cn0": cn0, "doppler": dop, "frames": n, "raw_ber": round(ber, 5), "fer_protected": float(fer.mean()),
            "sig_fer": float((g2 != g).any(1).mean()), "voice_ber": float(bad.mean()),
            "class_a_ber": float(bad.reshape(n, 2, cb)[:, :, :min(48, cb)].mean()),
            "undetected_at_limit": float((fer & (e <= 12 if name == "m17_3200" else e <= 24)).mean()), "errs_mean": float(e.mean())}


if __name__ == "__main__":
    jobs = [(n, rx, c, 0) for n in SCHEMES for rx in (("dm32", "sdr") if n in ("m17_3200", "imbe_uep_k5", "amr475_uep_k7", "imbe_p25") else ("dm32",)) for c in CN0]
    jobs += [(n, "dm32", c, d) for n in ("m17_3200", "imbe_uep_k5", "imbe_uep_k7", "imbe_p25", "amr475_uep_k7") for d in (4, 40) for c in (45, 48, 51, 54, 57, 60)]
    with Pool(4) as p:
        rows = p.map(job, jobs, chunksize=4)
    (HERE / "results" / "voice_fer.json").write_text(json.dumps({"label": "SIMULATION", "waveform": "4FSK 4800, outer 2400 Hz, RRC 0.2", "rows": rows}))
    for rx in ("dm32", "sdr"):
        for n in SCHEMES:
            if not any(x["scheme"] == n and x["rx"] == rx for x in rows):
                continue
            r = {x["cn0"]: x for x in rows if x["scheme"] == n and x["rx"] == rx and not x["doppler"]}
            print(f"{rx:5}{n:15}" + " ".join(f"{r[c]['fer_protected']:.3f}" for c in CN0), "| sig", " ".join(f"{r[c]['sig_fer']:.2f}" for c in CN0[:6]))
    for d in (4, 40):
        for n in ("m17_3200", "imbe_uep_k5", "imbe_uep_k7", "imbe_p25", "amr475_uep_k7"):
            print(d, n, [round(x["fer_protected"], 3) for x in rows if x["scheme"] == n and x["doppler"] == d])
