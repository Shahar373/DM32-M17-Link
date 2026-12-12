#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Receive-only SoapySDR adapter (SDRplay RSP1B via SoapySDRPlay3, ADALM-PLUTO via SoapyPlutoSDR, others).

Streams complex IQ into M17Link Core and prints one JSON line per decoded event, or records SigMF for later replay.

RECEIVE ONLY. This program never opens a TX stream, never calls a transmit API and never sets a TX gain or
frequency. On the PLUTO it only uses the RX channel. Use it on channels you are allowed to monitor (your own
lab signals, licensed amateur M17 channels). Recordings are tagged "m17link:synthetic": false and carry the
capture parameters, so a real capture is never confused with synthetic data.

HARDWARE_UNVERIFIED: written against the SoapySDR Python API; not yet run against a physical RSP1B or PLUTO.
"""
from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import signal
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host" / "sdk" / "python"))

MIN_RATE = 48_000
MAX_RATE = 10_000_000     # RSP1B's highest rate; the core decimates in two stages above 384 kS/s


def open_rx(driver_args: str, rate: float, centre: float, gain: float | None, antenna: str | None):
    import SoapySDR  # noqa: imported lazily so --help works without SoapySDR
    from SoapySDR import SOAPY_SDR_RX, SOAPY_SDR_CF32
    dev = SoapySDR.Device(driver_args)
    dev.setSampleRate(SOAPY_SDR_RX, 0, rate)
    dev.setFrequency(SOAPY_SDR_RX, 0, centre)
    if antenna:
        dev.setAntenna(SOAPY_SDR_RX, 0, antenna)
    if gain is None:
        dev.setGainMode(SOAPY_SDR_RX, 0, True)
    else:
        dev.setGainMode(SOAPY_SDR_RX, 0, False)
        dev.setGain(SOAPY_SDR_RX, 0, gain)
    st = dev.setupStream(SOAPY_SDR_RX, SOAPY_SDR_CF32, [0])
    dev.activateStream(st)
    return SoapySDR, dev, st


def write_meta(path: pathlib.Path, rate, centre, driver_args, gain, started):
    meta = {"global": {"core:datatype": "cf32_le", "core:sample_rate": rate, "core:version": "1.0.0",
                       "core:recorder": "m17link adapters/soapy/m17_soapy_rx.py",
                       "core:description": f"Receive-only capture via SoapySDR ({driver_args})",
                       "m17link:synthetic": False, "m17link:gain": gain},
            "captures": [{"core:sample_start": 0, "core:frequency": centre, "core:datetime": started}],
            "annotations": []}
    path.with_suffix(".sigmf-meta").write_text(json.dumps(meta, indent=2))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--driver", default="driver=sdrplay", help='SoapySDR args, e.g. "driver=sdrplay" or "driver=plutosdr"')
    ap.add_argument("--freq", type=float, required=True, help="M17 channel frequency in Hz")
    ap.add_argument("--offset", type=float, default=150e3, help="tune the SDR this far below the channel (avoids DC)")
    ap.add_argument("--rate", type=float, default=1_000_000)
    ap.add_argument("--gain", type=float, help="manual gain in dB (default AGC)")
    ap.add_argument("--antenna")
    ap.add_argument("--seconds", type=float, default=0, help="stop after this many seconds (0 = until Ctrl-C)")
    ap.add_argument("--record", help="also write SigMF (path without extension)")
    ap.add_argument("--invert", action="store_true")
    a = ap.parse_args(argv)
    if not (MIN_RATE <= a.rate <= MAX_RATE):
        raise SystemExit(f"--rate {a.rate:.0f} is outside {MIN_RATE}..{MAX_RATE} S/s. For the RSP1B use 2000000 "
                         "(or 2048000/6000000); for the PLUTO 1920000 or 2400000")
    from m17link import core
    centre = a.freq - a.offset
    started = datetime.datetime.now(datetime.timezone.utc).isoformat()
    soapy, dev, st = open_rx(a.driver, a.rate, centre, a.gain, a.antenna)
    rx = core.IqReceiver(a.rate, tune_offset_hz=a.offset, invert=a.invert,
                         on_event=lambda d, _e: print(json.dumps(d | {"source": "LIVE"}), flush=True))
    rec = None
    if a.record:
        p = pathlib.Path(a.record)
        write_meta(p, a.rate, centre, a.driver, a.gain, started)
        rec = open(p.with_suffix(".sigmf-data"), "wb")
    stop = {"flag": False}
    signal.signal(signal.SIGINT, lambda *_: stop.__setitem__("flag", True))
    buf = np.empty(65536, dtype=np.complex64)
    total, limit, overflows = 0, int(a.seconds * a.rate) if a.seconds else None, 0
    try:
        while not stop["flag"] and (limit is None or total < limit):
            r = dev.readStream(st, [buf], len(buf), timeoutUs=500000)
            if r.ret < 0:
                overflows += 1          # SOAPY_SDR_OVERFLOW / TIMEOUT: keep going, but count it
                continue
            x = buf[:r.ret].view(np.float32)
            rx.feed(x)
            if rec:
                rec.write(x.tobytes())
            total += r.ret
    finally:
        dev.deactivateStream(st)
        dev.closeStream(st)
        rx.flush()
        if rec:
            rec.close()
        print(json.dumps({"summary": True, "source": "LIVE", "samples": total, "stream_errors": overflows,
                          "channel_power": rx.channel_power(), "counters": rx.counters()}), flush=True)
        rx.close()


if __name__ == "__main__":
    main()
