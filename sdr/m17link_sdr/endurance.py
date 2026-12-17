# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Endurance: a long continuous synthetic IQ stream through ModemSession, with every event checked against what was
put in. SYNTHETIC; nothing transmits.

The stream is a schedule of segments, each with its own seed: text messages (corpus, Hebrew included), voice streams
(3200 and 1600, Codec 2 bits from the audio lab's golden vectors when present, else a fixed pattern), truncated
packets, corrupted packets (payload bytes flipped after encoding: the CRC must reject them), noise-only gaps, short
dropouts, impairments (CFO, CNR), and receiver discontinuities. Every interval (``report_every_s`` of signal time)
records CPU, RSS, throughput, decoder state and event counts, so growth or drift is visible, not hidden in a total.

Accounting per message: expected (clean, sent), decoded exactly, wrong (a decoded text that was never sent: a false
detection), missed (expected, not decoded). Truncated and corrupted transmissions are *not expected*: decoding one
of them would be counted as a false detection if its text differs, and as ``accepted_damaged`` if it matches.
"""
from __future__ import annotations

import collections
import json
import time

import numpy as np

from . import bench, channel, synth, testsig
from .modem import ModemSession

TEXTS = [testsig.CORPUS[k] for k in ("he_short", "he_telegram", "en_short", "mixed", "numbers", "punct",
                                     "multi_frame_he", "frame_boundary_24", "emoji_utf8_4byte")]


FRAME_S = 0.040


class Generator:
    def __init__(self, rate: float, offset: float, seed: int = 1, cnr_db: float = 18.0):
        self.rate, self.offset, self.seed, self.cnr = rate, offset, seed, cnr_db
        self.rng = np.random.default_rng(seed)
        self.k = 0
        self._cache: dict = {}
        from . import voice
        self.c3200 = (voice.golden_codec_bits(3200) or bytes(range(256)) * 4)[:16 * 75]      # 3 s
        self.c1600 = (voice.golden_codec_bits(1600) or bytes(range(256)) * 2)[:8 * 50]       # 2 s

    def _iq_text(self, text: str, mid: int) -> np.ndarray:
        key = ("t", text)
        if key not in self._cache:
            self._cache[key] = synth.to_iq(synth.baseband("sms", text, "4Z5ABC", msg_id=mid), self.rate, self.offset)
        return self._cache[key]

    def _payload_span(self, z: np.ndarray) -> tuple[float, float]:
        """Start and end (s) of the packet frames in one transmission from the core: 4 lead-in symbols, preamble,
        LSF, N frames, EOT, 4 tail symbols."""
        dur = len(z) / self.rate
        f0 = (4 + 2 * 192) / 4800.0
        f1 = dur - (4 + 192) / 4800.0
        return f0, f1

    def _iq_voice(self, mode: int) -> np.ndarray:
        key = ("v", mode)
        if key not in self._cache:
            from .voice import stream_iq
            z, _ = stream_iq(self.c3200 if mode == 3200 else self.c1600, mode, rate=self.rate, offset_hz=self.offset,
                             amplitude=1.0)
            self._cache[key] = z
        return self._cache[key]

    def next(self) -> tuple[np.ndarray, dict]:
        """One segment: (IQ including noise, description)."""
        self.k += 1
        r = self.rng.random()
        seg_seed = int(self.rng.integers(2 ** 31))
        amp = 0.3
        imp = channel.Impairments(cnr_db=self.cnr)
        desc: dict = {"n": self.k, "seed": seg_seed}
        if r < 0.55:
            text = TEXTS[int(self.rng.integers(len(TEXTS)))]
            z = self._iq_text(text, 1)
            if self.rng.random() < 0.2:
                imp.cfo_hz = float(self.rng.uniform(-4000, 4000))
            desc |= {"kind": "text", "text": text, "expected": True}
        elif r < 0.65:
            mode = 3200 if self.rng.random() < 0.6 else 1600
            z = self._iq_voice(mode)
            desc |= {"kind": "voice", "mode": mode, "expected": True}
        elif r < 0.72:
            text = TEXTS[int(self.rng.integers(len(TEXTS)))]
            z = self._iq_text(text, 1)
            f0, f1 = self._payload_span(z)
            # cut inside the payload frames, at least 20 ms (half a frame) before the last frame ends: the packet is
            # incomplete. A cut in the EOT leaves every payload frame intact, and accepting that is correct, not
            # damage. Measured (SYNTHETIC, CNR 18, both receivers): with the last 6-15 ms of the final frame missing,
            # the FEC still rebuilds the exact payload with a valid CRC; with 20 ms or more missing, never. A 10 ms
            # margin labelled such FEC recoveries as damage (sdr/docs/PERFORMANCE.md).
            z = z[: int(float(self.rng.uniform(f0, f1 - 0.020)) * self.rate)]
            desc |= {"kind": "truncated", "text": text, "expected": False}
        elif r < 0.79:
            text = TEXTS[int(self.rng.integers(len(TEXTS)))]
            bb = synth.baseband("sms", text, "4Z5ABC")
            # a burst of strong interference in the middle of the packet frames (after preamble + LSF)
            z = synth.to_iq(bb, self.rate, self.offset).copy()
            f0, f1 = self._payload_span(z)
            nfr = max(1, int(round((f1 - f0) / FRAME_S)))
            fa = f0 + FRAME_S * int(self.rng.integers(nfr)) + 0.005       # 30 ms inside one payload frame
            a = int(fa * self.rate)
            b = min(len(z), a + int(0.03 * self.rate))
            z[a:b] = np.exp(1j * self.rng.uniform(0, 2 * np.pi, b - a)).astype(np.complex64)
            desc |= {"kind": "corrupted", "text": text, "expected": False}
        elif r < 0.85:
            text = TEXTS[int(self.rng.integers(len(TEXTS)))]
            z = self._iq_text(text, 1)
            imp.dropouts = [(float(self.rng.uniform(0.1, 0.15)), 0.002)]
            desc |= {"kind": "text_dropout", "text": text, "expected": None}     # may or may not survive
        elif r < 0.88:
            desc |= {"kind": "discontinuity", "expected": False}
            z = np.zeros(int(0.05 * self.rate), np.complex64)
        else:
            z = np.zeros(int(float(self.rng.uniform(0.2, 1.5)) * self.rate), np.complex64)
            desc |= {"kind": "noise", "expected": False}
        gap = np.zeros(int(float(self.rng.uniform(0.15, 0.5)) * self.rate), np.complex64)
        x = np.concatenate([gap, z * np.float32(amp), gap])
        x = channel.apply(x, self.rate, imp, seed=seg_seed, signal_power=amp * amp)
        return x, desc


def run(signal_seconds: float, rate: float = 1_000_000.0, offset: float = 100_000.0, *, seed: int = 1,
        report_every_s: float = 60.0, block_s: float = 0.05, progress=None, realtime: bool = False) -> dict:
    events: list[dict] = []
    sess = ModemSession(rate, offset, events.append, label="SYNTHETIC")
    gen = Generator(rate, offset, seed)
    n_block = int(rate * block_s)
    t_sig = 0.0
    sent = collections.Counter()
    sent_voice = 0
    intervals = []
    totals = collections.Counter()
    damaged_texts = collections.Counter()
    optional = collections.Counter()          # texts through a short dropout: decoding them is allowed, not required
    c0, w0 = time.process_time(), time.perf_counter()
    last_c, last_w, last_sig = c0, w0, 0.0
    next_report = report_every_s
    max_block_ms = 0.0
    fed = 0
    max_lag_s = 0.0
    while t_sig < signal_seconds:
        z, d = gen.next()
        if d["kind"] == "discontinuity":
            sess.discontinuity("endurance")
            totals["discontinuities"] += 1
        totals["seg_" + d["kind"]] += 1
        if d["kind"] == "text":
            sent[d["text"]] += 1
        elif d["kind"] == "voice":
            sent_voice += 1
        elif d["kind"] in ("truncated", "corrupted"):
            damaged_texts[d["text"]] += 1
        elif d["kind"] == "text_dropout":
            optional[d["text"]] += 1
        for i in range(0, len(z), n_block):
            b = z[i:i + n_block]
            if realtime:
                # deadline pacing: block k may be fed once its last sample would have arrived from a live device
                due = w0 + fed / rate + len(b) / rate
                now = time.perf_counter()
                if now < due:
                    time.sleep(due - now)
                else:
                    max_lag_s = max(max_lag_s, now - due)     # the receiver (or the generator) fell behind
            t = time.perf_counter()
            sess.feed(b)
            dt = time.perf_counter() - t
            fed += len(b)
            max_block_ms = max(max_block_ms, dt * 1000)
        t_sig += len(z) / rate
        if t_sig >= next_report:
            next_report += report_every_s
            c, w = time.process_time(), time.perf_counter()
            st = sess.rx.decoder.stages.c
            iv = {"signal_s": round(t_sig, 1), "wall_s": round(w - w0, 1),
                  "cpu_share_of_realtime_pct": round(100 * (c - last_c) / max(1e-9, t_sig - last_sig), 1),
                  "x_realtime": round((t_sig - last_sig) / max(1e-9, w - last_w), 2), "rss_mb": bench.current_rss_mb(), "peak_rss_mb": bench.peak_rss_mb(),
                  "events": len(events), "messages": st["message_decoded"], "lsf_ok": st["lsf_valid"],
                  "crc_fail": st["crc_fail"], "rebuilds": st["decoder_rebuilds"], "queue": len(sess.rx._q),
                  "afc_state": sess.rx._afc_state, "activity": sess.activity.state,
                  "max_block_ms": round(max_block_ms, 2), "max_lag_s": round(max_lag_s, 3) if realtime else None}
            intervals.append(iv)
            if progress:
                progress(iv)
            last_c, last_w, last_sig = c, w, t_sig
            max_block_ms = 0.0
    sess.flush()
    wall, cpu = time.perf_counter() - w0, time.process_time() - c0
    got = collections.Counter(e["text"] for e in events if e["type"] == "packet")
    sent_set = set(sent) | set(damaged_texts) | set(TEXTS)
    exact = sum(min(got[t], sent[t]) for t in sent)
    extra = {t: got[t] - sent[t] for t in got if got[t] > sent[t]}
    beyond_optional = {t: v - optional[t] for t, v in extra.items() if v > optional[t]}
    false = sum(v for t, v in got.items() if t not in sent_set)
    voice_ev = [e for e in events if e["type"] == "voice"]
    rss = [iv["rss_mb"] for iv in intervals]
    return {
        "label": "SYNTHETIC", "machine": bench.machine(), "rate": rate, "seed": seed, "signal_s": round(t_sig, 1),
        "wall_s": round(wall, 1), "realtime_paced": realtime,
        "max_lag_behind_live_s": round(max_lag_s, 3) if realtime else None, "cpu_share_of_realtime_pct": round(100 * cpu / t_sig, 1),
        "segments": dict(totals), "texts_sent_clean": sum(sent.values()), "texts_decoded_exact": exact,
        "texts_missed": sum(sent.values()) - exact,
        "texts_through_dropout": sum(optional.values()),
        "texts_through_dropout_decoded": sum(min(v, optional[t]) for t, v in extra.items()),
        # a text decoded more often than it was sent clean or through a dropout: a truncated or corrupted copy of it
        # was accepted (damaged acceptance)
        "accepted_damaged": beyond_optional,
        "accepted_damaged_count": sum(beyond_optional.values()),
        "false_detections": false, "voice_sent": sent_voice, "voice_events": len(voice_ev),
        "voice_frames_missing": sum(e["stats"]["frames_missing"] for e in voice_ev),
        "voice_frames_ok": sum(e["stats"]["frames_ok"] for e in voice_ev),
        "events": collections.Counter(e["type"] for e in events),
        "rss_mb_first_last_max": [rss[0], rss[-1], max(rss)] if rss else None,
        "intervals": intervals,
        "final_decoder": {k: sess.rx.decoder.stages.c[k] for k in ("message_decoded", "crc_valid", "crc_fail",
                                                                    "lsf_valid", "lsf_fail", "discontinuities",
                                                                    "decoder_rebuilds", "duplicates")},
    }


def save(path, rep: dict) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=1, ensure_ascii=False, default=str)
