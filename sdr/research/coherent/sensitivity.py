"""Sensitivity of baseline / modem / coherent to transmitter-model mismatch, carrier offset, sample-clock error and
timing (SYNTHETIC; my own CPM transmitter model -> 48 kS/s IQ -> all three receivers on identical samples).
NOTE the transmitter model with dev_scale=1, alpha=0.5, lpf=0 is the M17 nominal; the *real* DM32 is unmeasured."""
from __future__ import annotations

import argparse
import json
import pathlib
import time

import numpy as np

from m17link_sdr import channel, sweep

from . import adapter, frames as F, rx as R

FS = F.FS
TEXT = "TEST 008 hello"


def make_trials(tx: F.TxModel, n: int, es: float, seed: int, cfo=0.0, sro_ppm=0.0, frac=None):
    rng = np.random.default_rng(seed)
    b = F.burst(TEXT)
    z0, _ = F.tx_baseband(b.sym, tx)
    out = []
    for _ in range(n):
        lead = int(rng.integers(6000, 10000))
        zz = np.concatenate([np.zeros(lead, complex), z0, np.zeros(9000, complex)])
        if frac is None:
            fr = rng.uniform(-0.5, 0.5)
        else:
            fr = frac
        if fr:
            X = np.fft.fft(zz)
            f = np.fft.fftfreq(len(zz), 1 / FS)
            zz = np.fft.ifft(X * np.exp(-2j * np.pi * f * fr / FS))
        zz = zz * np.exp(1j * (rng.uniform(0, 6.28) + 2 * np.pi * cfo * np.arange(len(zz)) / FS))
        zz = channel.resample_ppm(zz, sro_ppm).astype(np.complex128) if sro_ppm else zz
        var = F.SPS / 10 ** (es / 10)
        zz = zz + rng.normal(0, np.sqrt(var / 2), (len(zz), 2)).view(complex).ravel()
        out.append((0.3 * zz).astype(np.complex64))
    return b, out


def run_rx(name, z):
    rx = sweep.RECEIVERS[name](48000.0, 0.0)
    for i in range(0, len(z), 4096):
        rx.feed(z[i:i + 4096])
    rx.finish()
    ok = any(t == TEXT for t, _ in rx.got)
    wrong = sum(1 for t, _ in rx.got if t != TEXT)
    rx.close()
    return ok, wrong


def study(points, receivers, n, es, seed=11):
    rows = []
    for label, kw in points:
        tx = kw.get("tx", F.TxModel())
        b, zs = make_trials(tx, n, es, seed, cfo=kw.get("cfo", 0.0), sro_ppm=kw.get("sro", 0.0), frac=kw.get("frac"))
        row = {"point": label, "esn0_db": es, "trials": n}
        for r in receivers:
            res = [run_rx(r, z) for z in zs]
            row[r] = {"ok": sum(o for o, _ in res), "wrong": sum(w for _, w in res)}
        rows.append(row)
        print(json.dumps(row), flush=True)
    return rows


def points(which):
    P = []
    if "dev" in which:
        P += [(f"dev_scale={v}", {"tx": F.TxModel(dev_scale=v)}) for v in (0.9, 0.95, 1.0, 1.05, 1.1)]
    if "alpha" in which:
        P += [(f"alpha={v}", {"tx": F.TxModel(alpha=v)}) for v in (0.35, 0.5, 0.7, 1.0)]
    if "lpf" in which:
        P += [(f"lpf_hz={v}", {"tx": F.TxModel(lpf_hz=v)}) for v in (0.0, 4000.0, 2400.0, 1500.0)]
    if "cfo" in which:
        P += [(f"cfo_hz={v}", {"cfo": v}) for v in (0, 1000, 2500, 4000)]
    if "sro" in which:
        P += [(f"sro_ppm={v}", {"sro": v}) for v in (-100, -20, 0, 20, 100)]
    if "timing" in which:
        P += [(f"frac_delay={v}", {"frac": v}) for v in (0.0, 0.25, 0.5)]
    return P


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--which", default="dev,alpha,lpf,cfo,sro,timing")
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--es", type=float, default=11.0)
    ap.add_argument("--receivers", default="baseline,modem,coherent")
    ap.add_argument("--out")
    a = ap.parse_args()
    adapter.register()
    t0 = time.time()
    rows = study(points(a.which.split(",")), a.receivers.split(","), a.n, a.es)
    if a.out:
        p = pathlib.Path(a.out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"label": "SYNTHETIC", "seconds": round(time.time() - t0), "rows": rows}, indent=1))
