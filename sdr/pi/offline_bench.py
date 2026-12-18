#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Offline receiver benchmark for the Raspberry Pi 5: baseline, modem and (optionally) coherent on IDENTICAL recorded IQ.

Receive-only and file-only: it opens no radio, needs no network, transmits nothing, and sends no Telegram message.
Input: SigMF recordings (``*.sigmf-meta`` + ``*.sigmf-data``, written by ``m17link_sdr record`` or by --make-synthetic).
For every file and receiver it records decoded texts, LSF/CRC failures, wall time, process CPU time, the
real-time multiple (signal seconds / CPU seconds) and the peak resident memory, and writes JSON + Markdown.

Labels: FILE_REPLAY_PI when run on a Raspberry Pi (aarch64 + device-tree model), otherwise FILE_REPLAY_HOST. Recordings
made from the air are HARDWARE_RECORDING inputs; --make-synthetic ones are SYNTHETIC. The coherent receiver is a research
prototype (sdr/research/coherent, PR #33): it is only run when importable and with --receivers including it; it is never
the default and never used by the gateway. Timing on a host machine is not Pi performance.

    python sdr/pi/offline_bench.py --make-synthetic /tmp/iq --rate 1000000     # SYNTHETIC input, for the self-test
    python sdr/pi/offline_bench.py --recordings /tmp/iq --out /tmp/bench       # baseline + modem (+ coherent if present)
"""
from __future__ import annotations

import argparse
import json
import pathlib
import platform
import resource
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (ROOT, ROOT / "research", ROOT.parent / "host" / "sdk" / "python"):
    if p.is_dir() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402


def platform_info() -> dict:
    model = ""
    try:
        model = pathlib.Path("/proc/device-tree/model").read_bytes().rstrip(b"\0").decode()
    except OSError:
        pass
    gov = freq = None
    try:
        gov = pathlib.Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor").read_text().strip()
        freq = int(pathlib.Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq").read_text()) // 1000
    except (OSError, ValueError):
        pass
    pi = platform.machine() in ("aarch64", "arm64") and "raspberry" in model.lower()
    return {"machine": platform.machine(), "model": model or None, "python": platform.python_version(),
            "numpy": np.__version__, "governor": gov, "cpu_mhz": freq,
            "label": "FILE_REPLAY_PI" if pi else "FILE_REPLAY_HOST"}


def make_synthetic(out: pathlib.Path, rate: float, offset_hz: float, cnrs=(10, 14), seed: int = 1) -> list[pathlib.Path]:
    from m17link_sdr import channel, replay, testsig
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, cnr in enumerate(cnrs):
        tr = testsig.build(["HELLO FROM PLUTO", "בדיקה בעברית", "TEST 004"], rate=rate, offset_hz=offset_hz, seed=seed + i)
        z = channel.apply(tr.z, rate, channel.Impairments(cnr_db=cnr, cfo_hz=1500), seed=seed + i, signal_power=tr.signal_power)
        z = (z / max(1e-9, float(np.max(np.abs(z)))) * 0.5).astype(np.complex64)
        p = replay.write_sigmf(out / f"synthetic_cnr{cnr}", z, rate, 431_850_000.0, label="SYNTHETIC", offset_hz=offset_hz,
                               notes=f"SYNTHETIC bench input, CNR {cnr} dB, texts {tr.texts}", overwrite=True)
        (out / f"synthetic_cnr{cnr}.expect.json").write_text(json.dumps(tr.texts, ensure_ascii=False))
        paths.append(p)
    return paths


def available_receivers(want: list[str]) -> tuple[dict, dict]:
    from m17link_sdr import sweep
    skipped = {}
    if "coherent" in want:
        try:
            from coherent import adapter                       # sdr/research/coherent (PR #33, research only)
            adapter.register()
        except Exception as e:                                 # noqa: BLE001 - optional research code
            skipped["coherent"] = f"not available: {type(e).__name__}: {e}"
    return {k: sweep.RECEIVERS[k] for k in want if k in sweep.RECEIVERS}, skipped


def run_one(factory, path: pathlib.Path, chunk: int = 50_000) -> dict:
    from m17link_sdr import replay
    src = replay.FileSource(str(path))
    src.open()
    rate = src.rate
    meta = replay._meta_of(path)
    off = float(meta.get("global", {}).get("m17link:offset_hz", 0.0) or 0.0)
    rx = factory(rate, off)
    rss0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    w0, c0 = time.perf_counter(), time.process_time()
    n = 0
    for b in replay.replay(path, source=src, mode="fast", chunk=chunk):
        rx.feed(b.z)
        n += len(b.z)
    rx.finish()
    wall, cpu = time.perf_counter() - w0, time.process_time() - c0
    rss1 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    rx.close()
    src.close()
    sig_s = n / rate
    return {"file": path.name, "label": src.label, "rate_hz": rate, "offset_hz": off, "signal_s": round(sig_s, 3),
            "texts": [t for t, _ in rx.got], "lsf_fail": rx.lsf_fail, "crc_fail": rx.crc_fail,
            "wall_s": round(wall, 3), "cpu_s": round(cpu, 3), "x_realtime_cpu": round(sig_s / cpu, 2) if cpu else None,
            "peak_rss_mb": round(rss1 / 1024.0, 1), "rss_growth_mb": round((rss1 - rss0) / 1024.0, 1)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--recordings", help="directory or file(s) of SigMF recordings", nargs="*")
    ap.add_argument("--make-synthetic", metavar="DIR", help="write SYNTHETIC SigMF inputs to DIR and use them")
    ap.add_argument("--rate", type=float, default=1_000_000.0)
    ap.add_argument("--offset-hz", type=float, default=50_000.0)
    ap.add_argument("--receivers", default="baseline,modem,coherent")
    ap.add_argument("--repeat", type=int, default=1, help="repeat each run; the fastest is reported")
    ap.add_argument("--out", default="bench_out")
    a = ap.parse_args(argv)
    files: list[pathlib.Path] = []
    if a.make_synthetic:
        files += make_synthetic(pathlib.Path(a.make_synthetic), a.rate, a.offset_hz)
    for r in a.recordings or []:
        p = pathlib.Path(r)
        files += sorted(p.glob("*.sigmf-meta")) if p.is_dir() else [p]
    if not files:
        print("no input: give --recordings or --make-synthetic", file=sys.stderr)
        return 2
    facs, skipped = available_receivers([s.strip() for s in a.receivers.split(",") if s.strip()])
    rows = []
    for f in files:
        for name, fac in facs.items():
            best = min((run_one(fac, f) for _ in range(max(1, a.repeat))), key=lambda r: r["wall_s"])
            best["receiver"] = name
            exp = f.with_suffix("").with_name(f.with_suffix("").name + ".expect.json")
            if exp.exists():
                want = json.loads(exp.read_text())
                best["expected"] = len(want)
                best["decoded_ok"] = sum(1 for t in want if t in best["texts"])
            rows.append(best)
            print(f"{f.name:32} {name:9} decoded {len(best['texts'])} cpu {best['cpu_s']}s  x{best['x_realtime_cpu']}", flush=True)
    rep = {"platform": platform_info(), "receivers_run": list(facs), "receivers_skipped": skipped, "rows": rows,
           "note": "Identical IQ for every receiver. Host timing is not Pi performance; coherent is research-only."}
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "offline_bench.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False))
    md = [f"# Offline receiver benchmark ({rep['platform']['label']})", "",
          f"platform: {rep['platform']['model'] or rep['platform']['machine']}, Python {rep['platform']['python']}, "
          f"NumPy {rep['platform']['numpy']}, governor {rep['platform']['governor']}", "",
          "| file | receiver | decoded | LSF fail | CRC fail | CPU s | x real time | peak RSS MB |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        dec = f"{r.get('decoded_ok', len(r['texts']))}/{r['expected']}" if "expected" in r else str(len(r["texts"]))
        md.append(f"| {r['file']} | {r['receiver']} | {dec} | {r['lsf_fail']} | {r['crc_fail']} | {r['cpu_s']} | "
                  f"{r['x_realtime_cpu']} | {r['peak_rss_mb']} |")
    for k, v in skipped.items():
        md.append(f"\n{k}: {v}")
    (out / "offline_bench.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
