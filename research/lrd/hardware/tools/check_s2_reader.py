# SPDX-License-Identifier: MIT
"""LRD-S2's phase 2 reader and analysis against this folder's capture format, fixtures and host tool as they are now. SIMULATION.

    python3 tools/check_s2_reader.py --work DIR        S2's commit is taken from git into DIR/s2 and not changed   -> results/s2_reader.json

1. every example and every broken capture: both readers must say the same
2. S2's made-up weak carrier -> the laboratory image's own ring and command code -> lrdhost -> files -> S2's reader and carrier test"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
HW = HERE.parent
sys.path[:0] = [str(HERE), str(HW / "lab-host"), str(HW / "capture-v1")]
from exp_lrdm50 import S2, checkout  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--work", required=True)
    a = p.parse_args()
    lab = checkout(a.work)
    sys.path[:0] = [str(lab / "src"), str(lab / "phase2")]
    import lrdcap
    import lrdhost
    import simradio
    from lrdlab import analyse, capture as C, path as P, synth
    out, tmp = {"s2_commit": S2, "class": "SIMULATION", "captures": {}}, Path(tempfile.mkdtemp())
    want = json.loads((HW / "capture-v1/fixtures.json").read_text())
    lrdcap.main(["negatives", str(tmp)])
    for n in want["valid"]:
        c, (meta, x) = C.read(HW / "capture-v1/examples" / n), lrdcap.read(HW / "capture-v1/examples" / n)
        assert c.ok and c.x.tolist() == x.tolist(), n
    for n, codes in want["negative"].items():
        assert set(codes) <= set(C.read(tmp / n).codes), (n, codes, C.read(tmp / n).codes)
    out["examples_equal"], out["broken_captures_same_codes"] = len(want["valid"]), len(want["negative"])
    fw = simradio.build(tmp)
    for mode, baud, seconds in (("quiet", 115200, 5), ("window", 115200, 12), ("continuous", 250000, 20)):
        r = np.random.default_rng(7)
        z = P.noise(seconds + 4, r, 30)
        x = P.receive(z + np.exp(2j * np.pi * 300 * np.arange(z.size) / 24000), P.Hw(up=16, counts=synth.COUNTS), r)[4000:]
        x = np.r_[x, np.zeros(4096, np.int16)]
        radio = simradio.SimRadio(lambda k: x[k * 256:k * 256 + 256].tolist() if (k + 1) * 256 <= x.size else [0] * 256, lib=fw)
        g = lrdhost.capture(lrdhost.Lab(radio), mode=mode, seconds=seconds, baud=baud, source="synthetic", capture_id=f"t-{mode}")
        d = tmp / f"t-{mode}"
        lrdcap.write(d, g.raw, g.meta)
        c = C.read(d)
        assert c.ok and any((c.x == x[i:i + c.x.size]).all() for i in range(0, 4096, 256)), mode         # sample for sample what the detector gave
        n = c.longest()
        k = analyse.dm32(c)["carrier"]
        out["captures"][mode] = row = {"baud": baud, "longest_gapless_s": round((n[1] - n[0]) / c.rate, 3), "gaps": len(c.gaps), "warnings": [i for i in c.codes if i[0] in "EW"]}
        row["carrier_test"] = {x: (round(v, 3) if isinstance(v, float) else v) for x, v in k.items() if x in ("found", "why", "offset_hz", "deficit_db", "cn0_dbhz", "cn0", "hz_error", "drift_hz_s")}
        print(mode, row)
        assert row["longest_gapless_s"] >= 5 and k["found"] and not c.gaps
    (HW / "results/s2_reader.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
