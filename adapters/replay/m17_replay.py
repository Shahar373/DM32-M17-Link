#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Replay adapter: decode an M17 recording (SigMF or raw) with M17Link Core and print one JSON line per event.

Supported data types (SigMF core:datatype or --datatype):
  cf32_le  complex float32 IQ          ci16_le  complex int16 IQ
  ci8      complex int8 IQ             cu8      complex uint8 IQ (RTL-SDR style, offset 127.5)
  rf32_le  real float32 FM discriminator baseband in Hz (48 kHz, M17Link convention)

A recording whose SigMF global has "m17link:synthetic": true is reported as SYNTHETIC on every summary line.
Receive/decode only: nothing here can transmit.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host" / "sdk" / "python"))
from m17link import core  # noqa: E402

DTYPES = {"cf32_le": ("<f4", True, 1.0, 0.0), "ci16_le": ("<i2", True, 32768.0, 0.0),
          "ci8": ("i1", True, 128.0, 0.0), "cu8": ("u1", True, 127.5, 127.5), "rf32_le": ("<f4", False, 1.0, 0.0)}


def load_meta(path: pathlib.Path) -> tuple[pathlib.Path, dict]:
    """Return (data file, SigMF metadata dict or {}) for a .sigmf-meta, .sigmf-data or raw path."""
    if path.suffix == ".sigmf-meta":
        return path.with_suffix(".sigmf-data"), json.loads(path.read_text())
    meta = path.with_suffix(".sigmf-meta")
    return path, (json.loads(meta.read_text()) if meta.exists() else {})


def iter_blocks(data: pathlib.Path, dtype: str, block: int):
    np_t, cplx, scale, off = DTYPES[dtype]
    item = np.dtype(np_t).itemsize * (2 if cplx else 1)
    with open(data, "rb") as f:
        while True:
            b = f.read(block * item)
            b = b[: len(b) - len(b) % item]      # a truncated capture can end inside a sample: drop the stray bytes
            if not b:
                return
            x = (np.frombuffer(b, dtype=np_t).astype(np.float32) - off) / scale
            yield x


def run(path, datatype=None, rate=None, tune_hz=None, freq_hz=None, invert=False, block=48000, out=sys.stdout):
    data, meta = load_meta(pathlib.Path(path))
    g = meta.get("global", {})
    dtype = datatype or g.get("core:datatype") or "cf32_le"
    if dtype not in DTYPES:
        raise SystemExit(f"unsupported datatype {dtype!r}; supported: {', '.join(DTYPES)}")
    fs = float(rate or g.get("core:sample_rate") or 0)
    if fs <= 0:
        raise SystemExit("sample rate unknown: give --rate or a SigMF core:sample_rate")
    centre = None
    caps = meta.get("captures") or [{}]
    if caps[0].get("core:frequency") is not None:
        centre = float(caps[0]["core:frequency"])
    if tune_hz is None:
        tune_hz = (freq_hz - centre) if (freq_hz is not None and centre is not None) else 0.0
    synthetic = bool(g.get("m17link:synthetic", False))
    label = "SYNTHETIC" if synthetic else "RECORDING"

    def emit(d, _e):
        d["source"] = label
        out.write(json.dumps(d) + "\n")

    if DTYPES[dtype][1]:
        rx = core.IqReceiver(fs, tune_offset_hz=tune_hz, invert=invert, on_event=emit)
    else:
        if abs(fs - 48000.0) > 1:
            raise SystemExit("real baseband replay expects 48 kHz (M17Link rf32_le convention)")
        rx = core.Receiver(fs, invert=invert, on_event=emit)
    n = 0
    for x in iter_blocks(data, dtype, block):
        rx.feed(x)
        n += len(x) // (2 if DTYPES[dtype][1] else 1)
    rx.flush()
    summary = {"summary": True, "source": label, "file": str(data), "datatype": dtype, "sample_rate": fs,
               "tune_offset_hz": tune_hz, "samples": n, "counters": rx.counters()}
    out.write(json.dumps(summary) + "\n")
    rx.close()
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path", help=".sigmf-meta, .sigmf-data or raw file")
    ap.add_argument("--datatype", choices=sorted(DTYPES))
    ap.add_argument("--rate", type=float, help="sample rate (overrides SigMF)")
    ap.add_argument("--tune", type=float, help="channel offset from the IQ centre in Hz")
    ap.add_argument("--freq", type=float, help="channel frequency in Hz (offset computed from core:frequency)")
    ap.add_argument("--invert", action="store_true", help="invert symbol polarity")
    a = ap.parse_args(argv)
    run(a.path, a.datatype, a.rate, a.tune, a.freq, a.invert)


if __name__ == "__main__":
    main()
