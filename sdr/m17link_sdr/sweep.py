# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""SYNTHETIC channel sweeps: reproducible M17 transmissions through controlled impairments into one or more
receivers, with per-condition statistics (Wilson 95 % intervals), CSV rows, a JSON summary and optional plots.

Every trial is fully determined by (sweep name, parameter value, trial index, base seed); the seed is written to every
CSV row so a single failing trial can be re-run. Receivers are compared on *identical* IQ.

Nothing here transmits or touches hardware.
"""
from __future__ import annotations

import csv
import dataclasses
import json
import math
import pathlib
import platform
import time
from typing import Callable, Iterable

import numpy as np

from . import channel, testsig

LABEL = "SYNTHETIC"


# ---- receivers under test -------------------------------------------------------------------------------------------
class RxUnderTest:
    """Adapter: feed IQ, collect decoded texts with the input sample position at which each was reported."""
    name = "base"

    def __init__(self, rate: float, offset_hz: float):
        self.rate, self.offset = rate, offset_hz
        self.pos = 0
        self.got: list[tuple[str, int]] = []
        self.first_sync: int | None = None
        self.crc_fail = 0
        self.lsf_fail = 0

    def feed(self, z: np.ndarray) -> None:
        raise NotImplementedError

    def finish(self) -> None:
        pass

    def close(self) -> None:
        pass


class BaselineRx(RxUnderTest):
    """The existing receiver, unchanged: m17link_sdr.decoder.Decoder (C core front end)."""
    name = "baseline"

    def __init__(self, rate, offset_hz):
        super().__init__(rate, offset_hz)
        from .decoder import Decoder
        self.d = Decoder(rate, offset_hz, label="SYNTHETIC", on_message=self._m, on_event=self._e)

    def _m(self, m):
        self.got.append((m.text, self.pos))

    def _e(self, d):
        if d.get("event") == "sync" and self.first_sync is None:
            # the event's own sample index (48 kS/s since this decoder generation began) -> input samples
            self.first_sync = int(d.get("sample", 0) * self.rate / 48000)

    def feed(self, z):
        self.pos += len(z)
        self.d.feed(z)

    def finish(self):
        self.d.flush()
        c = self.d.stages.c
        self.crc_fail, self.lsf_fail = c["crc_fail"], c["lsf_fail"]

    def close(self):
        self.d.close()


class ModemRx(RxUnderTest):
    """The improved receiver: m17link_sdr.modem_rx.ModemReceiver (front end + the same decoder)."""
    name = "modem"

    def __init__(self, rate, offset_hz, **kw):
        super().__init__(rate, offset_hz)
        from .modem_rx import ModemReceiver
        self.r = ModemReceiver(rate, offset_hz, label="SYNTHETIC", on_message=self._m, on_event=self._e, **kw)

    def _m(self, m):
        self.got.append((m.text, self.pos))

    def _e(self, d):
        if d.get("event") == "sync" and self.first_sync is None:
            # the event's own sample index (48 kS/s since this decoder generation began) -> input samples
            self.first_sync = int(d.get("sample", 0) * self.rate / 48000)

    def feed(self, z):
        self.pos += len(z)
        self.r.feed(z)

    def finish(self):
        self.r.flush()
        c = self.r.decoder.stages.c
        self.crc_fail, self.lsf_fail = c["crc_fail"], c["lsf_fail"]

    def close(self):
        self.r.close()


RECEIVERS: dict[str, Callable[..., RxUnderTest]] = {"baseline": BaselineRx, "modem": ModemRx}


# ---- statistics ---------------------------------------------------------------------------------------------------
def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


@dataclasses.dataclass
class TrialResult:
    sweep: str
    param: str
    value: float | str
    receiver: str
    trial: int
    seed: int
    expected: int
    decoded_ok: int
    wrong_payload: int
    missed: int
    duplicates: int
    crc_fail: int
    lsf_fail: int
    sync_time_ms: float | None
    decode_latency_ms: float | None
    proc_s: float
    signal_s: float


def run_trial(rx_name: str, trial: testsig.Trial, imp: channel.Impairments, seed: int, chunking: str | int,
              rx_kw: dict | None = None) -> tuple[dict, float]:
    z = channel.apply(trial.z, trial.rate, imp, seed=seed, signal_power=trial.signal_power)
    rx = RECEIVERS[rx_name](trial.rate, trial.offset_hz, **(rx_kw or {}))
    t0 = time.perf_counter()
    for c in channel.chunks(z, chunking, seed=seed):
        rx.feed(c)
    rx.finish()
    proc = time.perf_counter() - t0
    rx.close()
    want = list(trial.texts)
    ok = wrong = dup = 0
    lat = None
    for text, pos in rx.got:
        if text in want:
            i = want.index(text)
            ok += 1
            want[i] = None  # type: ignore[call-overload]
            if lat is None:
                lat = (pos - trial.ends[i]) / trial.rate * 1000
        elif text in trial.texts:
            dup += 1
        else:
            wrong += 1
    exp = len(trial.texts)
    sync_ms = None
    if rx.first_sync is not None and trial.starts:
        sync_ms = round((rx.first_sync - trial.starts[0]) / trial.rate * 1000, 2)
    return {"expected": exp, "decoded_ok": ok, "wrong_payload": wrong, "missed": exp - ok, "duplicates": dup,
            "crc_fail": rx.crc_fail, "lsf_fail": rx.lsf_fail, "sync_time_ms": sync_ms,
            "decode_latency_ms": None if lat is None else round(lat, 2)}, proc


@dataclasses.dataclass
class Sweep:
    name: str
    param: str                         # an Impairments field, or "texts" / "chunking"
    values: list
    base: dict = dataclasses.field(default_factory=dict)      # fixed Impairments fields
    texts: list[str] = dataclasses.field(default_factory=lambda: [testsig.CORPUS["mixed"]])
    trials: int = 50
    rate: float = 250_000.0
    offset_hz: float = 50_000.0
    chunking: str | int = "variable"
    note: str = ""


def _imp(sw: Sweep, value) -> channel.Impairments:
    d = dict(sw.base)
    if sw.param in {f.name for f in dataclasses.fields(channel.Impairments)}:
        d[sw.param] = value
    return channel.Impairments(**d)


def run(sweeps: Iterable[Sweep], receivers: list[str], base_seed: int = 1, progress=None,
        rx_kw: dict[str, dict] | None = None) -> tuple[list[TrialResult], list[dict]]:
    rows: list[TrialResult] = []
    summary: list[dict] = []
    for sw in sweeps:
        for vi, v in enumerate(sw.values):
            imp = _imp(sw, v)
            texts = v if sw.param == "texts" else sw.texts
            texts = [testsig.CORPUS.get(t, t) for t in texts]
            chunking = v if sw.param == "chunking" else sw.chunking
            agg = {r: [] for r in receivers}
            for k in range(sw.trials):
                seed = (base_seed * 1_000_003 + hash_name(sw.name) * 7919 + vi * 104729 + k) % (2 ** 31)
                tr = testsig.build(texts, rate=sw.rate, offset_hz=sw.offset_hz, seed=seed, jitter_s=0.05)
                for r in receivers:
                    res, proc = run_trial(r, tr, imp, seed, chunking, (rx_kw or {}).get(r))
                    row = TrialResult(sw.name, sw.param, v if not isinstance(v, (list, tuple)) else str(v), r, k,
                                      seed, signal_s=round(len(tr.z) / tr.rate, 4), proc_s=round(proc, 5), **res)
                    rows.append(row)
                    agg[r].append(row)
            for r in receivers:
                summary.append(_summarise(sw, v, r, agg[r]))
                if progress:
                    progress(summary[-1])
    return rows, summary


def hash_name(s: str) -> int:
    h = 2166136261
    for ch in s.encode():
        h = ((h ^ ch) * 16777619) & 0xFFFFFFFF
    return h


def _summarise(sw: Sweep, v, r: str, rs: list[TrialResult]) -> dict:
    n = sum(x.expected for x in rs)
    ok = sum(x.decoded_ok for x in rs)
    lo, hi = wilson(ok, n)
    sync = [x.sync_time_ms for x in rs if x.sync_time_ms is not None]
    lat = [x.decode_latency_ms for x in rs if x.decode_latency_ms is not None]
    return {"sweep": sw.name, "param": sw.param, "value": v if not isinstance(v, (list, tuple)) else str(v),
            "receiver": r, "trials": len(rs), "transmissions": n, "decoded_ok": ok,
            "success_rate": round(ok / n, 4) if n else None, "ci95": [round(lo, 4), round(hi, 4)],
            "wrong_payload": sum(x.wrong_payload for x in rs), "missed": sum(x.missed for x in rs),
            "duplicates": sum(x.duplicates for x in rs), "crc_fail": sum(x.crc_fail for x in rs),
            "lsf_fail": sum(x.lsf_fail for x in rs),
            "sync_time_ms_median": round(float(np.median(sync)), 2) if sync else None,
            "decode_latency_ms_median": round(float(np.median(lat)), 2) if lat else None,
            "x_realtime": round(sum(x.signal_s for x in rs) / max(1e-9, sum(x.proc_s for x in rs)), 1)}


def write(out: pathlib.Path, rows: list[TrialResult], summary: list[dict], meta: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "trials.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=[x.name for x in dataclasses.fields(TrialResult)])
        w.writeheader()
        for r in rows:
            w.writerow(dataclasses.asdict(r))
    with open(out / "summary.csv", "w", newline="", encoding="utf-8") as f:
        keys = [k for k in summary[0] if k != "ci95"] + ["ci95_lo", "ci95_hi"] if summary else []
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for s in summary:
            d = {k: v for k, v in s.items() if k != "ci95"}
            d["ci95_lo"], d["ci95_hi"] = s["ci95"]
            w.writerow(d)
    doc = {"label": LABEL, "machine": platform.platform(), "python": platform.python_version(), **meta,
           "summary": summary}
    (out / "summary.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False, default=str), encoding="utf-8")


def plot(out: pathlib.Path, summary: list[dict]) -> list[str]:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return []
    made = []
    # fixed categorical slots per receiver (identity never follows rank); at most three series per chart
    slots = ["#257de0", "#f47230", "#00b894"]
    fixed = {"baseline": slots[0], "modem": slots[1]}
    text1, text2 = "#191919", "#666666"
    for name in dict.fromkeys(s["sweep"] for s in summary):
        ss = [s for s in summary if s["sweep"] == name]
        try:
            [float(s["value"]) for s in ss]
        except (TypeError, ValueError):
            continue            # categorical values (chunking modes, texts): the tables carry them
        fig, ax = plt.subplots(figsize=(6.4, 3.8), dpi=150)
        rec = list(dict.fromkeys(s["receiver"] for s in ss))[:3]
        spare = [c for c in slots if c not in [fixed.get(r) for r in rec]]
        xs = [float(s["value"]) for s in ss]
        dodge = (max(xs) - min(xs) or 1.0) * 0.008       # overlapping points stay visible
        for i, r in enumerate(rec):
            rr = [s for s in ss if s["receiver"] == r]
            x = [float(s["value"]) + (i - (len(rec) - 1) / 2) * dodge for s in rr]
            y = [s["success_rate"] for s in rr]
            lo = [s["success_rate"] - s["ci95"][0] for s in rr]
            hi = [s["ci95"][1] - s["success_rate"] for s in rr]
            c = fixed.get(r) or spare.pop(0)
            ax.errorbar(x, y, yerr=[lo, hi], marker="o", ms=5, lw=2, elinewidth=1, capsize=3, label=r, color=c,
                        markeredgecolor="white", markeredgewidth=1)
        ax.set_xlabel(ss[0]["param"], color=text2)
        ax.set_ylabel("exact payload decoded (fraction)", color=text2)
        ax.set_ylim(-0.02, 1.02)
        ax.grid(alpha=0.25, lw=0.6)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        for sp in ("left", "bottom"):
            ax.spines[sp].set_color("#bbbbbb")
        ax.tick_params(colors=text2, labelsize=8)
        ax.set_title(f"{name}  [SYNTHETIC, n={ss[0]['transmissions']} per point, 95% Wilson]", fontsize=9,
                     color=text1)
        if len(rec) > 1:
            ax.legend(fontsize=8, frameon=False, labelcolor=text1, loc="lower right")
        fig.tight_layout()
        p = out / f"{name}.png"
        fig.savefig(p)
        plt.close(fig)
        made.append(p.name)
    return made
