# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""ModemReceiver: the existing receiver (decoder.Decoder over the C core) behind a measured front end.

What it adds in front of the unchanged decoder (sdr/docs/RECEIVER_DSP.md has the measurements):

1. **AFC (automatic frequency control, coarse).** The C front end's channel filter is fixed around the nominal
   channel (8 kHz one-sided cutoff). A carrier that is several kHz off pushes one M17 sideband into the filter skirt,
   which costs several dB near threshold (baseline: CNR 8 dB, 3.6 kHz off -> 47 % decoded, 5 kHz -> 0 %). The front
   end keeps a short look-ahead (``lookahead_s``, default 32 ms): when energy appears in a window around the channel
   it averages the spectrum of the burst's first ``afc_acquire_s`` (16 ms, inside the 40 ms preamble), takes the
   noise-floor-corrected spectral centroid as the carrier offset (M17 4FSK with randomised data, and its preamble,
   is spectrally symmetric) and de-rotates the burst *from its first sample* by that offset. The correction is held
   for the whole burst (never changed inside a frame) and released after ``hang_s`` of silence.
2. **Fine offset report.** The decoder's sync fit already measures the residual offset (the discriminator DC, in Hz)
   at every sync burst; the total carrier offset is reported as applied correction + residual. It is *reported*, not
   fed back inside a burst.
3. **Spectral measurements** for telemetry and channel activity: in-channel level, noise floor, CNR estimate,
   clipping, DC (telemetry.py, activity.py).

It accepts exactly what decoder.Decoder accepts and calls the same callbacks, so it is a drop-in replacement
(``M17Demodulator`` in the gateway constructs a Decoder; the gateway hand-off shows the one-line change).

Nothing here transmits.
"""
from __future__ import annotations

import collections
import math
import time

import numpy as np

from .decoder import Decoder

M17_HALF_BW_HZ = 6_000.0          # one-sided 99 % occupied bandwidth of M17 4FSK, approximately
REF_BW_HZ = 12_500.0              # CNR reference bandwidth (as channel.py)


def _nfft_for(rate: float, seg_s: float = 0.004) -> int:
    n = 1 << max(8, int(math.floor(math.log2(max(256.0, rate * seg_s)))))
    return n


class PassbandReference:
    """Noise-floor reference that follows the receiver's actual passband (see docs/NOISE_FLOOR_ESTIMATOR.md).

    The original reference was every bin from the AFC window out to 0.45 x the sample rate. With a Pluto (analogue
    filter 200 kHz..56 MHz, 1 MS/s) most of those bins lie in the filter skirt or the stop band, where the noise is
    several dB *below* the noise in the channel, so the median under-estimated the in-channel floor by 5.4 dB (measured
    on the operator's Pi 5 + Pluto, RF bandwidth 200 and 400 kHz) and the channel read busy for ever.

    This class instead
      1. measures the noise level in narrow frequency bands (median of a few bins: a CW tone or the LO spike spoils
         one band, not the level) on both sides of the AFC window, smoothed over time while the channel is quiet;
      2. walks outward on each side from the window and stops where the level falls away (filter skirt); bands that
         stick out above the local level (an adjacent channel, a carrier, the LO spike) are skipped;
      3. fits the level of the accepted bands against frequency (both sides: interpolation across the window; one
         side: a bounded extrapolation) and takes the *predicted* in-window noise level, so a sloping or asymmetric
         passband does not bias the floor;
      4. reports ``ok=False`` when too few bins remain, the two sides disagree, or the fit is poor. The receiver then
         keeps the legacy estimate for its own energy decision but the activity detector reads the channel as
         UNKNOWN (busy): never a false IDLE.
    Nothing here changes a threshold.
    """

    BAND_HZ = 2_000.0
    GUARD_HZ = 4_000.0
    LIMIT_HZ = 160_000.0
    INNER_BANDS = 16
    DROP_DB = 2.0           # a band this far below the inner level is skirt: stop walking outward
    RISE_DB = 1.5           # a band this far above the inner level is interference: skip it
    MIN_BINS = 24
    MIN_BANDS_SIDE = 3
    MAX_SIDE_DISAGREE_DB = 3.0
    MAX_RESID_DB = 1.5
    MAX_CORR_DB = 3.0
    SEL_EVERY = 8
    WARM = 12
    SMOOTH = 1.0 / 16.0

    @classmethod
    def feasible(cls, fe: "SpectralFrontEnd") -> bool:
        return (np.abs(fe.f) <= cls.LIMIT_HZ).sum() > 0 and fe.out_mask is not None

    def __init__(self, fe: "SpectralFrontEnd"):
        self.fe = fe
        self.edge = float(np.max(np.abs(fe.f[fe.win_mask])))
        self.band = max(self.BAND_HZ, 4 * fe.bin_hz)
        lim = min(self.LIMIT_HZ, 0.45 * fe.rate)
        self.sides: list[list[tuple[np.ndarray, float]]] = []       # per side: [(bin indices, centre Hz)] outward
        for sign in (+1, -1):
            bands = []
            lo = self.edge + self.GUARD_HZ
            while lo + self.band <= lim:
                sel = np.nonzero((sign * fe.f >= lo) & (sign * fe.f < lo + self.band))[0]
                if len(sel) >= 2:
                    bands.append((sel, float(np.mean(fe.f[sel]))))
                lo += self.band
            self.sides.append(bands)
        self.nb = [len(b) for b in self.sides]
        width = max([len(sel) for b in self.sides for sel, _ in b] or [1])
        self.allb = [bc for b in self.sides for bc in b]
        idx = np.zeros((len(self.allb), width), np.int64)
        for i, (sel, _) in enumerate(self.allb):
            idx[i, :len(sel)] = sel
            idx[i, len(sel):] = sel[-1]
        self.idx = idx
        self.cent = np.array([c for _, c in self.allb], np.float64)
        self.lev: np.ndarray | None = None               # smoothed per-bin noise power of each band
        self.n = 0
        self.ok = False
        self.mask: np.ndarray | None = None              # accepted bins
        self.corr = 1.0                                  # in-window prediction / accepted-band median
        self.info: dict = {}
        self.selections = 0

    def reset(self) -> None:
        self.lev, self.n, self.ok, self.mask, self.corr, self.info = None, 0, False, None, 1.0, {}

    def update(self, P: np.ndarray, freeze: bool = False) -> None:
        """Fold the segment spectra P (k x nfft) in; re-select the reference every SEL_EVERY segments."""
        if not len(self.allb):
            return
        if freeze and self.lev is not None and self.mask is not None:
            return
        bm = np.median(P[:, self.idx], axis=2) / math.log(2)          # (k, nbands) per-segment band floor
        for row in bm:
            if self.lev is None:
                self.lev = row.astype(np.float64)
            else:
                a = max(self.SMOOTH, 1.0 / (self.n + 1))
                self.lev += a * (row - self.lev)
            self.n += 1
            if self.n >= self.WARM and (self.n % self.SEL_EVERY == 0 or self.mask is None):
                self._select()

    def _select(self) -> None:
        self.selections += 1
        L = 10 * np.log10(np.maximum(self.lev, 1e-30))
        off = 0
        acc_f, acc_l, side_anchor, side_used, mask_idx = [], [], [], [], []
        for sd, nb in zip(self.sides, self.nb):
            if nb == 0:
                side_anchor.append(None)
                off += nb
                continue
            Ls = L[off:off + nb]
            inner = Ls[:self.INNER_BANDS]
            anchor = float(np.percentile(inner, 20))
            side_anchor.append(anchor)
            low_run, used = 0, 0
            for j in range(nb):
                lv = Ls[j]
                if lv < anchor - self.DROP_DB:
                    low_run += 1
                    if low_run >= 2:
                        break
                    continue
                low_run = 0
                if lv > anchor + self.RISE_DB:
                    continue
                acc_f.append(self.cent[off + j])
                acc_l.append(lv)
                mask_idx.append(sd[j][0])
                used += 1
            side_used.append(used)
            off += nb
        anchors = [a for a in side_anchor if a is not None]
        bins = int(sum(len(m) for m in mask_idx))
        reasons = []
        if bins < self.MIN_BINS or sum(side_used) < 2 * self.MIN_BANDS_SIDE:
            reasons.append("few_bins")
        if len(anchors) == 2 and abs(anchors[0] - anchors[1]) > self.MAX_SIDE_DISAGREE_DB:
            reasons.append("sides_disagree")
        if reasons:
            self.ok, self.mask = False, None
            self.info = {"reasons": reasons, "bins": bins, "bands": sum(side_used)}
            return
        f = np.array(acc_f)
        y = np.array(acc_l)
        w = 1.0 / (1.0 + np.abs(f) / 20_000.0)
        two_sided = (f > 0).any() and (f < 0).any()
        quad = len(f) >= 12 and two_sided
        cols = [np.ones_like(f), f / 50_000.0] + ([(f / 50_000.0) ** 2] if quad else [])
        A = np.vstack(cols).T
        beta = np.linalg.lstsq(A * w[:, None], y * w, rcond=None)[0]
        resid = y - A @ beta
        keep = np.ones(len(y), bool)
        for _ in range(2):                                          # drop outliers once, refit
            keep = np.abs(resid) <= 2.0 * max(0.3, float(np.sqrt(np.mean(resid ** 2))))
            if keep.all() or keep.sum() < 2 * self.MIN_BANDS_SIDE:
                break
            beta = np.linalg.lstsq(A[keep] * w[keep, None], y[keep] * w[keep], rcond=None)[0]
            resid = y - A @ beta
        rms = float(np.sqrt(np.mean(resid[keep] ** 2)))
        fw = self.fe.f[self.fe.win_mask]
        pred_win_db = beta[0] + beta[1] * fw / 50_000.0 + (beta[2] * (fw / 50_000.0) ** 2 if quad else 0.0)
        pred_win = float(np.mean(10 ** (pred_win_db / 10)))
        ref_db = float(np.median(y))
        corr_db = 10 * math.log10(pred_win) - ref_db
        # one side only: the window is extrapolated, bounded by MAX_CORR_DB below
        if rms > self.MAX_RESID_DB:
            reasons.append("poor_fit")
        if abs(corr_db) > self.MAX_CORR_DB:
            reasons.append("large_correction")
        m = np.zeros(self.fe.nfft, bool)
        for sel in mask_idx:
            m[sel] = True
        self.mask = m
        self.corr = float(10 ** (corr_db / 10))
        self.ok = not reasons
        self.info = {"reasons": reasons, "bins": bins, "bands": sum(side_used), "two_sided": two_sided,
                     "fit_rms_db": round(rms, 2), "correction_db": round(corr_db, 2),
                     "sides_db": [None if a is None else round(a, 1) for a in side_anchor]}


class SpectralFrontEnd:
    """Per-segment power spectrum of the input around the channel; noise floor tracked while idle."""

    def __init__(self, rate: float, offset_hz: float, max_cfo_hz: float):
        self.rate, self.offset = rate, offset_hz
        self.nfft = _nfft_for(rate)
        self.bin_hz = rate / self.nfft
        f = np.fft.fftfreq(self.nfft, 1.0 / rate) - offset_hz
        f = (f + rate / 2) % rate - rate / 2                 # relative to the nominal channel, wrapped
        self.f = f
        self.win_mask = np.abs(f) <= M17_HALF_BW_HZ + max_cfo_hz
        self.win_n = int(self.win_mask.sum())
        outside = ~self.win_mask & (np.abs(f) <= rate * 0.45)
        self.out_mask = outside if outside.sum() >= max(16, self.nfft // 8) else None
        self.legacy_mask = self.out_mask                      # the original wide reference (estimator="wide")
        self.estimator = "passband"
        self.ref = PassbandReference(self) if PassbandReference.feasible(self) else None
        self.ref_ok = self.ref is None                        # no estimator -> the legacy answer, flagged as is
        self.w = np.hanning(self.nfft).astype(np.float32)
        self.wpow = float(np.sum(self.w ** 2))
        self.tail = np.zeros(0, np.complex64)
        self.floor_bin: float | None = None                  # noise power per bin (full-scale units)
        # per-bin background of the AFC search window (learned while the AFC is idle). The AFC works on the excess
        # over it, so energy that was there before a burst (an adjacent-channel signal leaking into the window, a
        # non-flat floor) does not pull the carrier estimate. Flat noise: identical to a scalar floor.
        self.bg: np.ndarray | None = None
        self.bg_n = 0

    def segments(self, z: np.ndarray) -> np.ndarray:
        """Return per-segment bin powers (k x nfft) for every whole segment in tail + z."""
        n = self.nfft
        z = np.concatenate([self.tail, z]) if len(self.tail) else z
        k = len(z) // n
        self.tail = z[k * n:].copy()
        if k == 0:
            return np.zeros((0, n), np.float32)
        s = z[: k * n].reshape(k, n) * self.w
        return (np.abs(np.fft.fft(s, axis=1)) ** 2 / (self.wpow * n)).astype(np.float32)

    def floors(self, P: np.ndarray, freeze: bool = False) -> np.ndarray:
        """Per-segment noise power per bin in the AFC window (the 'floor'), with the active estimator.
        ``freeze`` keeps the reference unchanged (a burst is in progress). Sets ``self.ref_ok``."""
        if self.estimator == "passband" and self.ref is not None:
            self.ref.update(P, freeze)
            self.ref_ok = self.ref.ok
            if self.ref.ok and self.ref.mask is not None:
                return np.median(P[:, self.ref.mask], axis=1) / math.log(2) * self.ref.corr
        else:
            self.ref_ok = True          # the legacy estimator makes no claim about itself
        src = P[:, self.legacy_mask] if self.legacy_mask is not None else P
        return np.median(src, axis=1) / math.log(2)

    def floor_of(self, p: np.ndarray) -> float:
        """Noise power per bin of one segment: the median outside the search window when the band is wide enough
        (robust to the signal), else the median of the whole spectrum."""
        src = p[self.legacy_mask] if self.legacy_mask is not None else p
        # the median of an exponential (chi-square 2 dof) variable is ln 2 times its mean
        return float(np.median(src)) / math.log(2)


class ModemReceiver:
    """Drop-in for decoder.Decoder with a coarse AFC and measurements. See the module docstring."""

    def __init__(self, rate: float, tune_offset_hz: float, *, afc: bool = True, max_cfo_hz: float = 8_000.0,
                 lookahead_s: float = 0.032, afc_acquire_s: float = 0.016, hang_s: float = 0.12,
                 energy_on_db: float = 3.0, energy_off_db: float = 1.5, prior_cfo_hz: float = 0.0,
                 channel_bw_hz: float = 6_000.0, dc_block: bool = False, floor_estimator: str = "passband",
                 on_ack=None, vd_repeats: str = "suppress", **decoder_kw):
        # ``on_ack`` and ``vd_repeats`` are NAMED on purpose: the Gateway decides whether this receiver can hand over VD receipts
        # (R-SDR-1) by looking for ``on_ack`` in ``inspect.signature(ModemReceiver).parameters`` (radio/modem.py), and a keyword
        # that only travels in **decoder_kw is invisible to that probe (found by the real-Gateway wrapper test)
        if floor_estimator not in ("passband", "wide"):
            raise ValueError("floor_estimator must be 'passband' or 'wide'")
        if afc and abs(tune_offset_hz) + M17_HALF_BW_HZ + max_cfo_hz > rate / 2:
            max_cfo_hz = max(0.0, rate / 2 - abs(tune_offset_hz) - M17_HALF_BW_HZ - 1000.0)
        self.rate, self.offset = float(rate), float(tune_offset_hz)
        self.afc_enabled, self.max_cfo = afc, float(max_cfo_hz)
        self.lookahead = int(lookahead_s * rate) if afc else 0
        self.acquire_n = max(1, int(round(afc_acquire_s * rate / _nfft_for(rate))))
        self.hang = max(1, int(round(hang_s * rate / _nfft_for(rate))))
        self.on_thr, self.off_thr = 10 ** (energy_on_db / 10), 10 ** (energy_off_db / 10)
        self.prior = float(prior_cfo_hz)
        self.dc_block = dc_block
        self._user_event = decoder_kw.pop("on_event", None)
        decoder_kw.setdefault("measure_level", False)
        self._user_message = decoder_kw.pop("on_message", None)
        decoder_kw["on_message"] = self._message     # the front end measures levels (no second FFT)
        self.decoder = Decoder(rate, tune_offset_hz, channel_bw_hz=channel_bw_hz, on_event=self._event, on_ack=on_ack,
                               vd_repeats=vd_repeats, **decoder_kw)
        self.fe = SpectralFrontEnd(rate, tune_offset_hz, self.max_cfo)
        self.fe.estimator = floor_estimator
        self._last_energetic = False
        self._step_run = 0
        self._settle = 0
        self._arun = 0
        self._ref_was_ok = False
        self._masks: dict[int, np.ndarray] = {}
        self._q: collections.deque[np.ndarray] = collections.deque()
        self._qn = 0
        self.n_in = 0                     # input samples received
        self.n_out = 0                    # samples released to the decoder
        self.seg_pos = 0                  # input sample index of the next spectral segment
        self._sched: list[tuple[int, float]] = []   # (from sample, correction Hz)
        self.cfo_applied = self.prior
        self._event_hz = self.prior          # the correction applied to the samples the decoder is processing now
        self._phase = 0.0
        self._dc = 0j
        # burst state
        self._burst = False
        self._quiet = 0
        self._acc: np.ndarray | None = None
        self._acc_n = 0
        self._burst_start = 0
        self._afc_state, self._run, self._synced, self._applied_at, self._reacquired = "idle", 0, False, 0, 0
        self.floor_learn = 8                     # segments of noise floor before the first trigger
        self.reacquire = int(0.2 * rate)         # re-estimate a held offset that produced no sync burst in 200 ms
        self.min_snr_win = 0.5                   # minimum signal/noise in the search window for an estimate
        # measurements (telemetry.py reads these)
        self.m = {"bursts": 0, "afc_estimates": 0, "cfo_estimate_hz": None, "cfo_estimate_snr_db": None,
                  "cfo_residual_hz": None, "cfo_total_hz": None, "sync_error": None, "last_sync_wall": None,
                  "channel_dbfs": None, "noise_floor_dbfs": None, "cnr_est_db": None, "clip_fraction": 0.0,
                  "clipped_samples": 0, "dc_dbfs": None, "input_rms_dbfs": None, "input_peak_dbfs": None,
                  "segments": 0, "energetic_segments": 0, "proc_s": 0.0, "max_block_proc_s": 0.0,
                  "floor_estimator": floor_estimator, "floor_reliable": False, "floor_reference_bins": None,
                  "floor_correction_db": None, "floor_resets": 0}
        self.segment_listeners: list = []          # called with (seg_end_sample, energetic, stats dict)
        self.block_proc: collections.deque = collections.deque(maxlen=2000)   # (seconds, samples) per feed()
        self.burst = {"cnr": collections.deque(maxlen=512), "peak_channel_dbfs": None, "start_sample": None}

    # ---- decoder passthrough ------------------------------------------------------------------------------------
    @property
    def stages(self):
        return self.decoder.stages

    @property
    def level(self):
        """The decoder's ChannelLevel (meaningful with measure_level=True; the front end measures levels anyway)."""
        return self.decoder.level

    def counters(self) -> dict:
        return self.decoder.counters()

    def _message(self, msg) -> None:
        """Fill the message's level from the front end's burst measurement (the decoder's own meter is off)."""
        if msg.level_dbfs is None:
            b = self.burst_summary()
            msg.level_dbfs, msg.above_floor_db = b["peak_channel_dbfs"], b["cnr_est_db"]
        if self._user_message:
            self._user_message(msg)

    def _event(self, d: dict) -> None:
        ev = d.get("event")
        # any frame the decoder locked onto is sync evidence for the AFC: a long packet or a voice stream emits
        # 'packet_frame' / 'stream' events after its first 'sync'. Counting only 'sync' made the AFC re-estimate
        # (and finally adopt the signal as background) in the middle of transmissions longer than ~0.6 s.
        if ev in ("sync", "packet_frame") or (ev == "lsf" and d.get("crc_ok")) or (
                ev == "stream" and (d.get("trusted") or d.get("lich_ok"))):
            self._synced = True
            if d.get("sync_error") is not None:
                self.m["sync_error"] = d.get("sync_error")
            self.m["last_sync_wall"] = time.time()
        if ev in ("lsf", "packet", "stream") and d.get("offset") is not None and (d.get("crc_ok") or d.get("trusted")
                                                                                    or d.get("lich_ok")):
            r = float(d["offset"])
            self.m["cfo_residual_hz"] = round(r, 1)
            self.m["cfo_total_hz"] = round(self._event_hz + r, 1)
        if d.get("offset") is not None:
            # 'offset' stays the decoder's residual (after the AFC's de-rotation); a consumer that wants the carrier's
            # offset from the nominal channel reads 'offset_total_hz' (the gateway's carrier_offset_hz counter does)
            d["afc_hz"] = round(self._event_hz, 1)
            d["offset_total_hz"] = round(self._event_hz + float(d["offset"]), 1)
        if self._user_event:
            self._user_event(d)

    # ---- input ----------------------------------------------------------------------------------------------------
    MAX_BLOCK_S = 0.25      # longer blocks are processed in slices of this duration (found by the extended regression tests)

    def feed(self, z: np.ndarray, block_wall: float | None = None) -> None:
        """One block of IQ. A block longer than ``MAX_BLOCK_S`` is processed in slices: the spectral decisions of a whole block
        are made before its samples are released, so a block of seconds (an offline file read in one piece) used to lose
        frames, while the same samples in blocks up to 0.25 s decode exactly (the receiver is chunk-size invariant again)."""
        n_max = max(4096, int(self.MAX_BLOCK_S * self.rate))
        if len(z) > n_max:
            for i in range(0, len(z), n_max):
                last = i + n_max >= len(z)
                self.feed(z[i:i + n_max], block_wall if last else None)
            return
        t0 = time.perf_counter()
        z = np.ascontiguousarray(z, dtype=np.complex64)
        if len(z) and not np.isfinite(z.view(np.float32)).all():
            bad = ~np.isfinite(z.real) | ~np.isfinite(z.imag)
            self.decoder.stages.inc("nonfinite_samples", int(bad.sum()))
            z = np.where(bad, np.complex64(0), z).astype(np.complex64)
        if len(z):
            self._measure_input(z)
            if self.dc_block:
                self._dc = 0.999 * self._dc + 0.001 * complex(np.mean(z))
                z = z - np.complex64(self._dc)
            P = self.fe.segments(z)
            if len(P):
                fe = self.fe
                floors = fe.floors(P, freeze=self._burst or self._last_energetic)
                if fe.ref_ok and not self._ref_was_ok and fe.estimator == "passband":
                    fe.floor_bin = None        # the tracked floor came from the legacy fallback: start from the good one
                self._ref_was_ok = bool(fe.ref_ok)
                if fe.ref is not None and fe.estimator == "passband":
                    self.m["floor_reference_bins"] = fe.ref.info.get("bins")
                    self.m["floor_correction_db"] = fe.ref.info.get("correction_db")
                wins = P[:, fe.win_mask].sum(axis=1)
                for i in range(len(P)):
                    self._segment(P[i], float(floors[i]), float(wins[i]))
        self.n_in += len(z)
        if self.lookahead:
            self._q.append(z)
            self._qn += len(z)
            self._release(self.n_in - self.lookahead, block_wall)
        else:
            self._out(z, block_wall)
        dt = time.perf_counter() - t0
        self.m["proc_s"] += dt
        self.m["max_block_proc_s"] = max(self.m["max_block_proc_s"], dt)
        self.block_proc.append((dt, len(z)))

    STEP_DB = 4.0           # a reference level this far from the tracked floor ...
    STEP_SEGMENTS = 3       # ... for this many segments in a row is a common-mode level step (gain / AGC)
    SIGNAL_OVER_REF = 3.0   # window power per bin above this many times the reference floor is a signal, not a level step
    SETTLE_SEGMENTS = 32    # segments (about 0.13 s) the channel reads UNKNOWN while the floor is learned again

    def _track_level_step(self, floor: float, winsum: float = 0.0) -> None:
        """The receive gain moved (the Pluto's slow_attack AGC does this on its own): every level, reference and window,
        moves together. The tracked floor and a held AFC state are then stale (they would read the new noise as a
        carrier for as long as the AFC needs to adopt it as background), so relearn at once. The channel reads UNKNOWN
        (busy) while that happens. A broadband interferer that raises the whole reference looks the same and is
        adopted as noise after the settle time: ``floor_resets`` counts these so the caller can see them."""
        fb = self.fe.floor_bin
        if fb is None or not self.fe.ref_ok or floor <= 0 or fb <= 0:
            self._step_run = 0
            return
        # A gain step moves the reference AND the channel window together: the window still reads like the noise around
        # it. A transmission arriving moves the window far above the reference (the reference bands lie outside the
        # signal's own spectrum; only its skirts reach them). IR-S4-8: after a digital-zero gap the skirts of the next
        # burst alone raised the reference by tens of dB, which looked like a level step, and the receiver reset itself in
        # the middle of the burst's preamble. A window clearly above its own reference is a signal, never a level step.
        if winsum > self.SIGNAL_OVER_REF * self.fe.win_n * floor:
            self._step_run = 0
            return
        if abs(10 * math.log10(floor / fb)) > self.STEP_DB:
            self._step_run += 1
            if self._step_run >= self.STEP_SEGMENTS:
                self._reset_level(floor)
        else:
            self._step_run = 0

    def _reset_level(self, floor: float | None = None) -> None:
        fe = self.fe
        fe.floor_bin = floor
        fe.bg, fe.bg_n = None, 0
        self._afc_state, self._burst, self._acc, self._run, self._quiet = "idle", False, None, 0, 0
        if self.cfo_applied != self.prior:
            self._schedule(self.seg_pos, self.prior)
        self._step_run = 0
        self._settle = self.SETTLE_SEGMENTS
        self.m["floor_resets"] += 1

    def notify_gain_change(self) -> None:
        """The caller changed the receive gain: every level moves together, so forget the learned reference and the
        floor (the activity detector reads UNKNOWN until they are measured again). Call it right after the gain write."""
        if self.fe.ref is not None:
            self.fe.ref.reset()
        self.fe.ref_ok = False
        self._reset_level(None)
        self.m["floor_reliable"] = False
        self._last_energetic = False

    def _measure_input(self, z: np.ndarray) -> None:
        x = z.view(np.float32)
        clip = int(np.count_nonzero(np.abs(x) >= 0.999))
        self.m["clipped_samples"] += clip
        p = float(np.mean(np.abs(z) ** 2))
        self.m["input_rms_dbfs"] = round(10 * math.log10(p + 1e-20), 1)
        self.m["input_peak_dbfs"] = round(20 * math.log10(float(np.max(np.abs(z))) + 1e-10), 1)
        self.m["clip_fraction"] = round(self.m["clipped_samples"] / max(1, 2 * (self.n_in + len(z))), 7)
        self.m["dc_dbfs"] = round(20 * math.log10(abs(complex(np.mean(z))) + 1e-10), 1)

    def _chan_mask(self, cfo: float) -> np.ndarray:
        key = round(cfo / self.fe.bin_hz)
        if key not in self._masks:
            if len(self._masks) > 64:
                self._masks.clear()
            self._masks[key] = np.abs(self.fe.f - key * self.fe.bin_hz) <= REF_BW_HZ / 2
        return self._masks[key]

    def _segment(self, p: np.ndarray, floor: float, winsum: float) -> None:
        fe = self.fe
        seg_start = self.seg_pos
        self.seg_pos += fe.nfft
        self.m["segments"] += 1
        if fe.estimator == "passband":
            self._track_level_step(floor, winsum)
        self.m["floor_reliable"] = bool(fe.ref_ok) and self._settle == 0
        if self._settle:
            self._settle -= 1
        if not self._burst:
            fe.floor_bin = floor if fe.floor_bin is None else 0.95 * fe.floor_bin + 0.05 * floor
        nf = fe.floor_bin if fe.floor_bin is not None else floor
        ratio = winsum / (nf * fe.win_n + 1e-30)
        energetic = ratio >= (self.off_thr if self._burst else self.on_thr)
        self._last_energetic = energetic
        # in-channel level around the carrier (as estimated for this burst), and the CNR estimate in the 12.5 kHz
        # reference band
        cfo_now = (self.m["cfo_estimate_hz"] or 0.0) if self._afc_state == "holding" else 0.0
        pch = float(p[self._chan_mask(cfo_now)].sum())
        noise_ref = nf * REF_BW_HZ / fe.bin_hz
        self.m["channel_dbfs"] = round(10 * math.log10(pch + 1e-20), 1)
        self.m["noise_floor_dbfs"] = round(10 * math.log10(noise_ref + 1e-20), 1)
        exc = pch - noise_ref
        self.m["cnr_est_db"] = round(10 * math.log10(exc / noise_ref), 1) if exc > 0 else None
        if energetic:
            self.m["energetic_segments"] += 1
            if self.m["cnr_est_db"] is not None:
                self.burst["cnr"].append(self.m["cnr_est_db"])
            pk = self.burst["peak_channel_dbfs"]
            self.burst["peak_channel_dbfs"] = self.m["channel_dbfs"] if pk is None else max(pk, self.m["channel_dbfs"])
        if self.afc_enabled:
            self._afc(p, nf, seg_start)
        for fn in self.segment_listeners:
            fn(self.seg_pos, energetic, self.m)

    BG_SMOOTH_BINS = 9      # width (bins) of the boxcar applied to a snapshot adopted as background

    @classmethod
    def _smooth_bg(cls, pw: np.ndarray) -> np.ndarray:
        """A background adopted from ONE 4 ms segment is a periodogram: every bin is an exponential variate, so the
        ratio ``mean(pw / bg)`` of later noise against it is inflated (E[1/chi2] is unbounded) and noise alone keeps
        re-triggering the AFC for seconds after a long carrier has gone. Smoothing over a few bins keeps the carrier's
        shape and removes the per-bin scatter (long-carrier finding of the offline integration tests)."""
        k = cls.BG_SMOOTH_BINS
        if k <= 1 or len(pw) < 2 * k:
            return pw.copy()
        pad = np.concatenate([pw[:k // 2][::-1], pw, pw[-(k // 2):][::-1]])
        return np.convolve(pad, np.ones(k) / k, mode="valid")[:len(pw)]

    def _afc(self, p: np.ndarray, nf: float, seg_start: int) -> None:
        """idle -> acquiring (energy for 2 segments) -> holding (estimate applied) -> idle (quiet for hang_s).
        No estimate below the minimum SNR; a held estimate with no sync burst after reacquire_s is re-estimated; after
        the last re-estimate the energy is taken as background (not M17) and the AFC returns to idle.
        Energy here is the whitened excess over the per-bin background (``SpectralFrontEnd.bg``)."""
        st = self._afc_state
        fe = self.fe
        pw = p[fe.win_mask].astype(np.float64)
        if fe.bg is None or fe.bg_n < self.floor_learn:
            fe.bg = pw.copy() if fe.bg is None else fe.bg + (pw - fe.bg) / (fe.bg_n + 1)
            fe.bg_n += 1
            return
        bg = np.maximum(fe.bg, max(0.1 * nf, 1e-20))     # digital silence: no 0/0
        ratio = float(np.mean(pw / bg))
        energetic = ratio >= (self.off_thr if st != "idle" else self.on_thr)
        if st == "idle" and not energetic:
            fe.bg += 0.05 * (pw - fe.bg)
        if st == "idle":
            self._run = self._run + 1 if energetic else 0
            if self._run == 1:
                self._acc, self._acc_n, self._burst_start = p.astype(np.float64), 1, seg_start
            elif self._run >= 2:
                self._acc += p
                self._acc_n += 1
                self._afc_state, self._burst, self._quiet, self._reacquired = "acquiring", True, 0, 0
                self.burst = {"cnr": collections.deque(maxlen=512), "peak_channel_dbfs": None,
                              "start_sample": self._burst_start}
                self.m["bursts"] += 1
            return
        # a single energetic segment (a noise outlier above the 1.5 dB release level) is not carrier evidence: it must not
        # restart the hang, or noise alone keeps the AFC 'holding' (floor frozen, channel busy) for ever
        self._arun = self._arun + 1 if energetic else 0
        if energetic and self._arun >= 2:
            self._quiet = 0
        else:
            self._quiet += 1
            if self._quiet >= self.hang:
                self._afc_state, self._burst, self._acc, self._run = "idle", False, None, 0
                if self.cfo_applied != self.prior:
                    self._schedule(self.seg_pos, self.prior)
                return
        if st == "holding":
            if not self._synced and self.seg_pos - self._applied_at > self.reacquire:
                if self._reacquired < 3:
                    self._afc_state, self._acc, self._acc_n = "acquiring", None, 0
                    self._burst_start = seg_start
                    self._reacquired += 1
                else:
                    # energy that never produced an M17 sync: background (e.g. a steady adjacent signal)
                    fe.bg = self._smooth_bg(pw)
                    self.m["afc_background_adopted"] = self.m.get("afc_background_adopted", 0) + 1
                    self._afc_state, self._burst, self._acc, self._run = "idle", False, None, 0
                    if self.cfo_applied != self.prior:
                        self._schedule(self.seg_pos, self.prior)
            return
        # acquiring
        if self._acc is None:
            self._acc, self._acc_n = p.astype(np.float64), 1
        else:
            self._acc += p
            self._acc_n += 1
        if self._acc_n < self.acquire_n:
            return
        avg, k = self._acc / self._acc_n, self._acc_n
        self._acc = None
        m = fe.win_mask
        e = np.maximum(avg[m] / bg - 1.0, 0.0)          # whitened excess over the background, per bin
        tot = float(e.sum())
        snr_win = tot / (m.sum() + 1e-30)
        if tot <= 0 or snr_win < self.min_snr_win:
            self._burst_start = self.seg_pos           # keep acquiring on the next segments
            return
        cfo = float(np.sum(e * fe.f[m]) / tot)
        # after subtracting the floor, the clipped noise left in each bin (about sigma/sqrt(2 pi) of the floor,
        # sigma = 1/sqrt(segments averaged)) is symmetric about the nominal centre and pulls the centroid towards
        # zero by the share of power it holds; undo that expected bias
        frac = max(0.2, 1.0 - (0.3989 / math.sqrt(k)) / snr_win)
        cfo = max(-self.max_cfo, min(self.max_cfo, cfo / frac))
        self.m["afc_estimates"] += 1
        self.m["cfo_estimate_hz"] = round(cfo, 1)
        self.m["cfo_estimate_snr_db"] = round(10 * math.log10(snr_win), 1)
        self._afc_state, self._synced, self._applied_at = "holding", False, self.seg_pos
        # apply from the start of the burst while it is still in the look-ahead (one segment early)
        self._schedule(max(self._burst_start - fe.nfft, self.n_out), cfo)

    def _schedule(self, at: int, hz: float) -> None:
        self._sched.append((max(at, self.n_out), hz))

    # ---- release to the decoder with the correction ------------------------------------------------------------------
    def _release(self, upto: int, block_wall) -> None:
        while self._q and self.n_out < upto:
            z = self._q[0]
            take = min(len(z), upto - self.n_out)
            if take == len(z):
                self._q.popleft()
            else:
                self._q[0] = z[take:]
                z = z[:take]
            self._qn -= take
            self._out(z, block_wall)

    def _out(self, z: np.ndarray, block_wall) -> None:
        if not len(z):
            return
        if not self.afc_enabled:
            self.decoder.feed(z, block_wall)
            self.n_out += len(z)
            return
        pieces = []
        start, end = self.n_out, self.n_out + len(z)
        cut = start
        self._sched.sort()
        while self._sched and self._sched[0][0] < end:
            at, hz = self._sched.pop(0)
            if at > cut:
                pieces.append((cut, at, self.cfo_applied))
                cut = at
            self.cfo_applied = hz
        pieces.append((cut, end, self.cfo_applied))
        out = np.empty_like(z)
        for a, b, hz in pieces:
            seg = z[a - start:b - start]
            if hz:
                w = -2 * math.pi * hz / self.rate
                ph = (self._phase + w * np.arange(len(seg))).astype(np.float32)
                rot = np.empty(len(seg), np.complex64)
                rot.real = np.cos(ph)
                rot.imag = np.sin(ph)
                out[a - start:b - start] = seg * rot
                self._phase = (self._phase + w * len(seg)) % (2 * math.pi)
            else:
                out[a - start:b - start] = seg
        # feed piece by piece so that an event reports the correction in effect for its own samples (one chunk can
        # hold the end of a burst and the return to the prior)
        for a, b, hz in pieces:
            self._event_hz = hz
            self.decoder.feed(out[a - start:b - start], block_wall)
        self._event_hz = self.cfo_applied
        self.n_out = end

    # ---- life cycle ---------------------------------------------------------------------------------------------------
    def flush(self) -> None:
        self._release(self.n_in, None)
        self.decoder.flush()

    def discontinuity(self, why: str = "gap") -> None:
        self._release(self.n_in, None)
        self._burst, self._acc, self._sched, self._afc_state, self._run = False, None, [], "idle", 0
        self.cfo_applied = self.prior
        self.decoder.discontinuity(why)

    def retune(self, rate: float, tune_offset_hz: float, frequency_hz: float | None = None) -> None:
        self._release(self.n_in, None)
        self.rate, self.offset = float(rate), float(tune_offset_hz)
        self.fe = SpectralFrontEnd(rate, tune_offset_hz, self.max_cfo)
        self.fe.estimator = floor_estimator
        self._last_energetic = False
        self._masks = {}
        self.lookahead = int(0.032 * rate) if self.afc_enabled else 0
        self.seg_pos = self.n_in
        self._burst, self._acc, self._sched, self._afc_state, self._run = False, None, [], "idle", 0
        self.cfo_applied = self.prior
        self.decoder.retune(rate, tune_offset_hz, frequency_hz)

    def close(self) -> None:
        try:
            self.flush()
        finally:
            self.decoder.close()

    def burst_summary(self) -> dict:
        """The current (or last) burst: median CNR estimate over its energetic segments, its peak in-channel level
        and the carrier offset measured for it."""
        c = list(self.burst["cnr"])
        return {"cnr_est_db": round(float(np.median(c)), 1) if c else None,
                "peak_channel_dbfs": self.burst["peak_channel_dbfs"], "cfo_total_hz": self.m["cfo_total_hz"],
                "cfo_estimate_hz": self.m["cfo_estimate_hz"], "sync_error": self.m["sync_error"]}

    @property
    def last_message(self):
        return self.decoder.last_message

    @property
    def _rf_on(self) -> bool:            # what the gateway's PlutoBackend.channel_busy() reads today
        return self._burst or self.decoder._rf_on
