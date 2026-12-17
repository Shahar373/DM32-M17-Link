# SPDX-License-Identifier: MIT
"""Offline, SYNTHETIC evaluation of the gateway's M17 modulator and both receivers at common sample rates.

Carrier amplitude is 0.3 (unit-circle IQ x 0.3); the noise column is the per-sample sigma at 1 MS/s (scaled to equal PSD).
Question (operator decision, 2026-12-17): is a common 1.2 MS/s for RX and TX workable (250 samples per symbol; 25 x
the 48 kHz baseband), or a common 1.0 MS/s (not an integer ratio: 20.83 x), or are separate rates needed?

This measures the SOFTWARE only: modulate -> add noise / carrier offset -> demodulate. It says nothing about the
Pluto, its filters, its clock, or the DM32. No hardware is touched. Run:

    python gateway/tests/lab/eval_sample_rate.py --out result.json [--trials 20]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "vgw"))
from m17link_vgw.radio.modem import M17Demodulator, M17Modulator, sdr_modem_parts  # noqa: E402

TEXTS = ["שלום", "שלום, אני בדרך, אגיע בעוד עשר דקות", "hello 123"]


def one(rate: float, lo_offset: float, receiver: str, text: str, cfo: float, noise: float, seed: int):
    """One burst through the chain. Returns (decoded_ok, offset_error_hz or None, decode_cpu_s)."""
    got = []
    dem = M17Demodulator(rate, lo_offset, got.append, receiver=receiver)
    try:
        z = M17Modulator(rate, lo_offset + cfo).text_iq("SHAHAR-2", "SHAHAR-1", text, 0.3)
        pad = np.zeros(int(rate * 0.15), np.complex64)
        zz = np.concatenate([pad, z, pad, pad])
        rng = np.random.default_rng(seed)
        if noise:
            # ``noise`` is the per-sample sigma AT 1 MS/s; it is scaled with sqrt(rate / 1e6) so every rate sees the
            # same noise power spectral density (an equal in-band SNR), not the same per-sample noise
            sg = noise * np.sqrt(rate / 1_000_000.0)
            zz = zz + (rng.normal(0, sg, len(zz)) + 1j * rng.normal(0, sg, len(zz)))
        zz = zz.astype(np.complex64)
        n = int(rate * 0.05)
        t0 = time.process_time()
        for i in range(0, len(zz), n):
            dem.feed(zz[i:i + n])
        dem.flush()
        cpu = time.process_time() - t0
        ok = [g.text for g in got if g.kind == "text"] == [text]
        off = dem.counters().get("carrier_offset_hz")
        return ok, (None if off is None else abs(off - cfo)), cpu, len(zz) / rate
    finally:
        dem.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--trials", type=int, default=10)
    a = ap.parse_args()
    receivers = ["baseline"] + (["modem"] if sdr_modem_parts() else [])
    rates = [1_000_000.0, 1_200_000.0]
    lo_offsets = [50_000.0, 100_000.0]
    cfos = [0.0, 3600.0, -5000.0]
    noises = [0.05, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3]
    rows = []
    for rate in rates:
        for lo in lo_offsets:
            for rx in receivers:
                for cfo in cfos:
                    for nz in noises:
                        ok = fails = 0
                        errs, cpus, secs = [], [], 0.0
                        for k in range(a.trials):
                            text = TEXTS[k % len(TEXTS)]
                            r, e, c, d = one(rate, lo, rx, text, cfo, nz, 1000 + k)
                            ok += bool(r)
                            fails += not r
                            if e is not None:
                                errs.append(e)
                            cpus.append(c)
                            secs += d
                        rows.append({"rate": rate, "samples_per_symbol": rate / 4800, "ratio_to_48k": rate / 48000,
                                     "lo_offset_hz": lo, "receiver": rx, "cfo_hz": cfo, "noise_sigma": nz,
                                     "trials": a.trials, "decoded": ok, "failed": fails,
                                     "offset_error_median_hz": None if not errs else round(float(np.median(errs)), 1),
                                     "cpu_per_audio_second": round(sum(cpus) / secs, 3)})
                        print(rows[-1], flush=True)
    out = {"label": "SYNTHETIC, HOST, no hardware", "when": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "python": sys.version.split()[0], "numpy": np.__version__, "sdr_modem": sdr_modem_parts() is not None,
           "rows": rows}
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
