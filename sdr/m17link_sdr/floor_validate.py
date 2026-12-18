# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Receive-only comparative validation of the noise-floor estimators (wide / passband / lab local reference).

It compares, on the same channel, one run per *mode*:
    wide_agc         original wide reference, Pluto AGC (slow_attack)
    passband_agc     passband-aware estimator, AGC
    passband_manual  passband-aware estimator, manual gain (default 40 dB)
    local_manual     the laboratory 18..35 kHz reference, manual gain (diagnostic comparison only)
    local_agc        same with AGC (diagnostic, optional)
Sources: ``pluto`` (live, receive-only: pluto_iio, never writes a TX attribute), ``file`` (SigMF replay, the same
recording for every mode), ``synthetic`` (receiver-filtered noise + M17 bursts, optional AGC-like gain motion;
SYNTHETIC, not a Pluto). It never transmits, never touches Telegram, never starts the gateway.

Per mode it records state transitions, busy / idle share, floor reliability, reference bins, noise floor, gain
(read back) and gain changes, automatic floor resets, AFC state shares, valid messages, time to return to IDLE after
each valid message, CPU and peak memory; exports CSV + JSON. Labels: HARDWARE (live), FILE_REPLAY, SYNTHETIC.
    python -m m17link_sdr.floor_validate --source synthetic --out out/
    python -m m17link_sdr.floor_validate --source pluto --channel-hz 431850000 --duration 120 --out out/ --prompt
"""
from __future__ import annotations

import argparse
import csv
import json
import pathlib
import resource
import time

import numpy as np

from . import activity, rxfilter, testsig
from .modem_rx import ModemReceiver

MODES = {
    "wide_agc": {"estimator": "wide", "gain": "slow_attack"},
    "passband_agc": {"estimator": "passband", "gain": "slow_attack"},
    "passband_manual": {"estimator": "passband", "gain": "manual"},
    "local_manual": {"estimator": "local", "gain": "manual"},
    "local_agc": {"estimator": "local", "gain": "slow_attack"},
}
DEFAULT_MODES = ("wide_agc", "passband_agc", "passband_manual", "local_manual")


def build_rx(estimator: str, rate: float, offset: float, on_message=None) -> ModemReceiver:
    rx = ModemReceiver(rate, offset, label="VALIDATION", floor_estimator="wide" if estimator == "local" else estimator,
                       on_message=on_message)
    if estimator == "local":                       # the laboratory reference, as a runtime-only mask (diagnostic)
        fe = rx.fe
        freq = np.abs(fe.f)
        fe.legacy_mask = (freq > 18_000) & (freq <= 35_000) & (~fe.win_mask)
    return rx


# ---- sources ----------------------------------------------------------------------------------------------------
class SynthSource:
    """Receiver-filtered noise with M17 bursts; ``agc`` moves the gain the way an AGC might (drops after a strong burst,
    recovers slowly). The gain track is returned so the tool can report 'gain changes' for a source with no readback."""
    label = "SYNTHETIC"

    def __init__(self, rate=1_000_000.0, offset=50_000.0, bw=200_000.0, seconds=40.0, agc=False, cnr_db=15.0, bursts=5,
                 seed=1):
        self.rate, self.offset = rate, offset
        tr = testsig.build(["HELLO FROM PLUTO"] * bursts, rate=rate, offset_hz=offset, seed=seed, lead_s=2.0, gap_s=6.0, tail_s=2.0)
        n = max(len(tr.z), int(seconds * rate))
        noise = rxfilter.filtered_noise(n, rate, bw, lo_offset_hz=offset, sigma=0.01, seed=seed + 50)
        ref = 2 * 0.01 ** 2 * 12_500.0 / rate
        z = noise.copy()
        z[:len(tr.z)] += (tr.z * np.sqrt(ref * 10 ** (cnr_db / 10) / tr.signal_power)).astype(np.complex64)
        self.starts, self.ends = tr.starts, tr.ends
        self.gain_db = np.zeros(int(n / rate * 100) + 2)
        if agc:
            g, tgt = 0.0, 0.0
            hot = np.zeros(len(self.gain_db), bool)
            for a, b in zip(tr.starts, tr.ends):
                hot[int(a / rate * 100):int(b / rate * 100) + 1] = True
            for i in range(len(self.gain_db)):
                if hot[i]:
                    g = max(-8.0, g - 0.8)        # attack
                else:
                    g = min(0.0, g + 0.02)        # slow recovery
                self.gain_db[i] = g
            t = np.arange(n) / rate
            z = (z * (10 ** (np.interp(t, np.arange(len(self.gain_db)) / 100.0, self.gain_db) / 20)).astype(np.float32)).astype(np.complex64)
        self.z = z

    def blocks(self, chunk=32768):
        for i in range(0, len(self.z), chunk):
            yield self.z[i:i + chunk], None

    def gain_at(self, t_s: float):
        return float(self.gain_db[min(len(self.gain_db) - 1, int(t_s * 100))])


class FileSrc:
    label = "FILE_REPLAY"

    def __init__(self, path):
        from . import replay
        self.path = path
        self._rp = replay
        self.src = replay.FileSource(str(path))
        self.src.open()
        self.rate = self.src.rate
        meta = replay._meta_of(path)
        self.offset = float(meta.get("global", {}).get("m17link:offset_hz", 0.0) or 0.0)
        self.src.close()

    def blocks(self, chunk=32768):
        for b in self._rp.replay(self.path, mode="fast", chunk=chunk):
            yield b.z, None

    def gain_at(self, t_s):
        return None


class PlutoSrc:
    label = "HARDWARE"

    def __init__(self, uri, channel_hz, rate, lo_offset, bw, gain_mode, gain_db, duration):
        from .sources import PlutoIioSource
        self.src = PlutoIioSource(uri, rate=rate, channel_hz=channel_hz, lo_offset_hz=lo_offset, bandwidth_hz=bw,
                                  gain_mode=gain_mode, gain_db=gain_db if gain_mode == "manual" else None)
        self.src.open()
        self.rate, self.offset, self.duration = self.src.rate, -lo_offset if False else lo_offset, duration
        self._g = None

    def blocks(self, chunk=0):
        t_end = time.time() + self.duration
        while time.time() < t_end:
            b = self.src.read(1.0)
            if b is not None:
                yield b.z, self.src.gain_readback()

    def gain_at(self, t_s):
        return self._g

    def close(self):
        self.src.close()


# ---- the run ------------------------------------------------------------------------------------------------------
def run_mode(mode: str, src, *, rx_offset: float | None = None) -> dict:
    spec = MODES[mode]
    rate = src.rate
    off = src.offset if rx_offset is None else rx_offset
    msgs: list[float] = []
    rx = build_rx(spec["estimator"], rate, off, on_message=lambda m: msgs.append(rx.n_in / rate))
    sig_t = {"t": 0.0}
    det = activity.ActivityDetector(rate, clock=lambda: sig_t["t"]).attach(rx)
    rows: list[dict] = []          # per segment, thinned to ~10 Hz for the time series
    trans: list[tuple[float, str]] = []
    state_t = {k: 0.0 for k in activity.STATES}
    afc_t: dict[str, float] = {}
    c = {"seg": 0, "rel": 0, "energetic": 0}
    last = {"state": None, "t": 0.0, "resets": 0}
    gains: list[tuple[float, float]] = []
    last_hw_gain = {"v": None}
    seg_s = rx.fe.nfft / rate
    last_energy_t = {"t": None}
    idle_after_energy: list[float] = []

    def on_seg(end_sample, energetic, m):
        t = end_sample / rate
        sig_t["t"] = t
        c["seg"] += 1
        c["rel"] += int(bool(m["floor_reliable"]))
        c["energetic"] += int(energetic)
        st = det.state
        state_t[st] += seg_s
        afc_t[rx._afc_state] = afc_t.get(rx._afc_state, 0.0) + seg_s
        if st != last["state"]:
            trans.append((round(t, 3), st))
            if st == activity.IDLE and last_energy_t["t"] is not None:
                idle_after_energy.append(round(t - last_energy_t["t"], 3))
                last_energy_t["t"] = None
            last["state"] = st
        if energetic:
            last_energy_t["t"] = t
        if c["seg"] % max(1, int(0.1 / seg_s)) == 0:
            rows.append({"t_s": round(t, 2), "state": st, "busy": int(det.busy()), "floor_reliable": int(bool(m["floor_reliable"])),
                         "ref_bins": m.get("floor_reference_bins"), "noise_floor_dbfs": m.get("noise_floor_dbfs"),
                         "cnr_db": m.get("cnr_est_db"), "afc_state": rx._afc_state, "floor_resets": m.get("floor_resets"),
                         "gain_db": last_hw_gain["v"] if last_hw_gain["v"] is not None else src.gain_at(t)})

    rx.segment_listeners.append(on_seg)
    w0, c0 = time.perf_counter(), time.process_time()
    rss0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    n = 0
    for z, hwg in src.blocks():
        if hwg is not None:
            if last_hw_gain["v"] is not None and abs(hwg - last_hw_gain["v"]) >= 0.5:
                gains.append((round(n / rate, 2), hwg))
            last_hw_gain["v"] = hwg
        rx.feed(z)
        n += len(z)
    rx.flush()
    wall, cpu = time.perf_counter() - w0, time.process_time() - c0
    sig_s = n / rate
    if isinstance(src, SynthSource):
        g = src.gain_db
        gains = [(round(i / 100.0, 2), float(g[i])) for i in range(1, len(g)) if abs(g[i] - g[i - 100 if i >= 100 else 0]) >= 3.0 and i % 100 == 0]
    ret = []
    for tm in msgs:                      # time from a valid message to the next IDLE
        nxt = [t for t, s in trans if s == activity.IDLE and t >= tm]
        ret.append(round(nxt[0] - tm, 3) if nxt else None)
    tot = max(1e-9, sum(state_t.values()))
    out = {"mode": mode, "estimator": spec["estimator"], "gain_mode": spec["gain"], "label": src.label, "rate_hz": rate,
           "signal_s": round(sig_s, 2), "state_share": {k: round(v / tot, 4) for k, v in state_t.items()},
           "busy_pct": round(100 * (1 - state_t[activity.IDLE] / tot), 2), "idle_pct": round(100 * state_t[activity.IDLE] / tot, 2),
           "floor_reliable_pct": round(100 * c["rel"] / max(1, c["seg"]), 2), "energetic_pct": round(100 * c["energetic"] / max(1, c["seg"]), 2),
           "ref_bins": rx.m.get("floor_reference_bins"), "noise_floor_dbfs_last": rx.m.get("noise_floor_dbfs"),
           "gain_changes": len(gains), "gain_events": gains[:50], "floor_resets": rx.m["floor_resets"],
           "afc_state_share": {k: round(v / tot, 4) for k, v in afc_t.items()}, "afc_estimates": rx.m["afc_estimates"],
           "valid_messages": len(msgs), "message_times_s": [round(t, 2) for t in msgs],
           "return_to_idle_after_message_s": ret, "idle_after_last_energy_s": idle_after_energy,
           "transitions": len(trans), "cpu_s": round(cpu, 3), "wall_s": round(wall, 3),
           "cpu_load_of_realtime_pct": round(100 * cpu / max(1e-9, sig_s), 2), "peak_rss_mb": round(
               resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1), "rss_growth_mb": round(
               (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - rss0) / 1024.0, 1)}
    rx.close()
    return {"summary": out, "transitions": trans, "series": rows}


def export(results: list[dict], out: pathlib.Path, meta: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    flat = []
    for r in results:
        s = dict(r["summary"])
        for k in ("state_share", "afc_state_share", "gain_events", "message_times_s", "return_to_idle_after_message_s",
                  "idle_after_last_energy_s"):
            s[k] = json.dumps(s[k])
        flat.append(s)
    with open(out / "floor_validate_summary.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(flat[0]))
        w.writeheader()
        w.writerows(flat)
    with open(out / "floor_validate_transitions.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["mode", "t_s", "state"])
        for r in results:
            for t, s in r["transitions"]:
                w.writerow([r["summary"]["mode"], t, s])
    with open(out / "floor_validate_series.csv", "w", newline="", encoding="utf-8") as f:
        cols = ["mode"] + list(results[0]["series"][0]) if results and results[0]["series"] else ["mode"]
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in results:
            for row in r["series"]:
                w.writerow({"mode": r["summary"]["mode"], **row})
    (out / "floor_validate.json").write_text(json.dumps({"meta": meta, "results": [
        {"summary": r["summary"], "transitions": r["transitions"]} for r in results]}, indent=1, ensure_ascii=False))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--source", choices=("synthetic", "file", "pluto"), default="synthetic")
    ap.add_argument("--modes", default=",".join(DEFAULT_MODES))
    ap.add_argument("--duration", type=float, default=120.0, help="seconds per mode (live)")
    ap.add_argument("--file", help="SigMF recording (file source)")
    ap.add_argument("--uri", default="ip:192.168.2.1")
    ap.add_argument("--channel-hz", type=float, default=431_850_000.0)
    ap.add_argument("--rate", type=float, default=1_000_000.0)
    ap.add_argument("--lo-offset-hz", type=float, default=50_000.0, help="channel above the LO (RX LO = channel - this)")
    ap.add_argument("--rf-bandwidth-hz", type=float, default=200_000.0)
    ap.add_argument("--manual-gain-db", type=float, default=40.0)
    ap.add_argument("--synthetic-seconds", type=float, default=40.0)
    ap.add_argument("--prompt", action="store_true", help="wait for Enter before each live mode (operator transmits)")
    ap.add_argument("--out", default="floor_validate_out")
    a = ap.parse_args(argv)
    modes = [m.strip() for m in a.modes.split(",") if m.strip()]
    bad = [m for m in modes if m not in MODES]
    if bad:
        ap.error(f"unknown mode(s) {bad}; choose from {sorted(MODES)}")
    results = []
    for mode in modes:
        if a.source == "synthetic":
            src = SynthSource(a.rate, a.lo_offset_hz, a.rf_bandwidth_hz, a.synthetic_seconds, agc=MODES[mode]["gain"] != "manual")
        elif a.source == "file":
            if not a.file:
                ap.error("--file is required for --source file")
            src = FileSrc(a.file)
        else:
            if a.prompt:
                input(f"\n[{mode}] gain {MODES[mode]['gain']}. Press Enter, then send DM32 test messages for {a.duration:.0f} s... ")
            src = PlutoSrc(a.uri, a.channel_hz, a.rate, a.lo_offset_hz, a.rf_bandwidth_hz, MODES[mode]["gain"],
                           a.manual_gain_db, a.duration)
        try:
            r = run_mode(mode, src, rx_offset=a.lo_offset_hz if a.source == "pluto" else None)
        finally:
            if hasattr(src, "close"):
                src.close()
        results.append(r)
        s = r["summary"]
        print(f"{mode:16} busy {s['busy_pct']:6.2f}%  idle {s['idle_pct']:6.2f}%  reliable {s['floor_reliable_pct']:6.2f}%  "
              f"msgs {s['valid_messages']}  resets {s['floor_resets']}  gain_changes {s['gain_changes']}  cpu {s['cpu_load_of_realtime_pct']}%", flush=True)
    export(results, pathlib.Path(a.out), {"source": a.source, "rate_hz": a.rate, "lo_offset_hz": a.lo_offset_hz,
                                          "rf_bandwidth_hz": a.rf_bandwidth_hz, "manual_gain_db": a.manual_gain_db,
                                          "label": results[0]["summary"]["label"], "receive_only": True})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
