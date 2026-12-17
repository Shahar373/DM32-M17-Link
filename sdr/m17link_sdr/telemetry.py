# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Versioned signal-quality telemetry (schema ``m17link.sdr.telemetry.v1``).

Every metric carries its *kind*, so a dashboard can show it without knowing DSP:

  measured     computed directly from the samples or counted events (dBFS levels, clipping, CRC counts)
  estimated    inferred with a model and an error (CNR, frequency offset, error rates without a reference)
  reference    computed against known transmitted bits (only BERT test frames; or the synthetic test harness)
  hardware     reported by the device driver (gain, temperature, overflow counters)
  unsupported  not available from this receiver or device: the value is null, with a reason

No metric is reported in dBm (there is no calibrated power reference) and BER is never reported as measured
without reference bits. Field names follow the gateway's SignalReport where they overlap (level_dbfs, snr_db,
above_floor_db, fec_corrected, rssi_dbm: null).
"""
from __future__ import annotations

import datetime
import json
import math

import numpy as np

SCHEMA = "m17link.sdr.telemetry.v1"
MEASURED, ESTIMATED, REFERENCE, HARDWARE, UNSUPPORTED = "measured", "estimated", "reference", "hardware", "unsupported"


def _m(value, unit: str, kind: str, note: str = "") -> dict:
    if isinstance(value, (np.floating, np.integer)):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        value = None
    d = {"value": value, "unit": unit, "kind": kind}
    if note:
        d["note"] = note
    return d


def _pct(xs: list[float], q: float) -> float | None:
    return round(float(np.percentile(xs, q)) * 1000, 3) if xs else None


def snapshot(rx, *, label: str = "LIVE", source: dict | None = None, hw: dict | None = None,
             activity=None) -> dict:
    """A telemetry document for a ModemReceiver ``rx`` (and optionally the device ``hw`` stats and the channel
    ``activity`` detector)."""
    m = rx.m
    st = rx.decoder.stages.c
    cnt = rx.decoder.counters() or {}
    hw = hw or {}
    source = source or {}
    burst = rx.burst_summary()
    fec_tot = cnt.get("fec_total_bits") or 0
    lsf_n = st["lsf_valid"] + st["lsf_fail"]
    pk_n = st["crc_valid"] + st["crc_fail"]
    proc = [p for p, _ in rx.block_proc]
    lat = [p for p, n in rx.block_proc if n]
    samples = sum(n for _, n in rx.block_proc)
    rtf = (samples / rx.rate) / sum(proc) if proc and sum(proc) > 0 else None
    bert_bits = None
    metrics = {
        # levels (uncalibrated)
        "level_dbfs": _m(m["channel_dbfs"], "dBFS", MEASURED, "power in the 12.5 kHz channel, last 4 ms segment"),
        "burst_peak_level_dbfs": _m(burst["peak_channel_dbfs"], "dBFS", MEASURED),
        "input_rms_dbfs": _m(m["input_rms_dbfs"], "dBFS", MEASURED, "whole IQ band, last block"),
        "input_peak_dbfs": _m(m["input_peak_dbfs"], "dBFS", MEASURED),
        "noise_floor_dbfs": _m(m["noise_floor_dbfs"], "dBFS/12.5kHz", ESTIMATED,
                               "median bin power outside the channel window, scaled to 12.5 kHz"),
        "snr_db": _m(burst["cnr_est_db"], "dB", ESTIMATED, "CNR in 12.5 kHz, median over the last burst"),
        "rssi_dbm": _m(None, "dBm", UNSUPPORTED, "no calibrated power reference"),
        "clip_fraction": _m(m["clip_fraction"], "ratio", MEASURED, "I or Q at >= 0.999 full scale"),
        "dc_dbfs": _m(m["dc_dbfs"], "dBFS", MEASURED, "mean of the last block"),
        # frequency and timing
        "cfo_hz": _m(m["cfo_total_hz"], "Hz", ESTIMATED, "AFC correction + residual from the sync fit"),
        "cfo_afc_estimate_hz": _m(m["cfo_estimate_hz"], "Hz", ESTIMATED, "spectral centroid at burst start"),
        "cfo_residual_hz": _m(m["cfo_residual_hz"], "Hz", ESTIMATED),
        "cfo_estimate_snr_db": _m(m["cfo_estimate_snr_db"], "dB", ESTIMATED),
        "sync_error": _m(m["sync_error"], "normalised MSE", MEASURED,
                         "least-squares misfit of the last sync burst (0 = perfect)"),
        "timing_error": _m(None, "symbols", UNSUPPORTED, "the C core re-times at every sync burst but does not "
                           "report the correction"),
        # frames and FEC
        "lsf_ok": _m(st["lsf_valid"], "count", MEASURED), "lsf_crc_fail": _m(st["lsf_fail"], "count", MEASURED),
        "packets_crc_ok": _m(st["crc_valid"], "count", MEASURED),
        "packets_crc_fail": _m(st["crc_fail"], "count", MEASURED),
        "stream_frames_trusted": _m(st["stream_trusted"], "count", MEASURED),
        "stream_frames_untrusted": _m(st["stream_untrusted"], "count", MEASURED),
        "messages": _m(st["message_decoded"], "count", MEASURED),
        "messages_rejected": _m(st["message_rejected"], "count", MEASURED),
        "frame_error_rate": _m(round(st["lsf_fail"] / lsf_n, 4) if lsf_n else None, "ratio", ESTIMATED,
                               "LSF CRC failures / LSF candidates; candidates include noise locks"),
        "packet_error_rate": _m(round(st["crc_fail"] / pk_n, 4) if pk_n else None, "ratio", ESTIMATED,
                                "packet CRC failures / assembled packets"),
        "fec_corrected": _m(cnt.get("fec_corrected_bits"), "bits", MEASURED, "bits the Viterbi decoder changed"),
        "fec_corrected_ratio": _m(round(cnt["fec_corrected_bits"] / fec_tot, 5) if fec_tot else None, "ratio",
                                  ESTIMATED, "corrected / decoded coded bits: a channel BER estimate, not a BER"),
        "ber": _m(bert_bits, "ratio", UNSUPPORTED, "needs reference bits (M17 BERT frames)"),
        # processing
        "processing_latency_p50_ms": _m(_pct(lat, 50), "ms", MEASURED, "feed() time per block"),
        "processing_latency_p95_ms": _m(_pct(lat, 95), "ms", MEASURED),
        "processing_latency_p99_ms": _m(_pct(lat, 99), "ms", MEASURED),
        "realtime_factor": _m(round(rtf, 1) if rtf else None, "x", MEASURED, "signal seconds per CPU second"),
        "decoder_lookahead_ms": _m(round(rx.lookahead / rx.rate * 1000, 1), "ms", MEASURED),
        "nonfinite_samples": _m(st["nonfinite_samples"], "count", MEASURED),
        "discontinuities": _m(st["discontinuities"], "count", MEASURED),
        # device
        "sample_rate_sps": _m(rx.rate, "S/s", MEASURED if not hw else HARDWARE),
        "rx_gain_db": _m(hw.get("rx_gain_db"), "dB", HARDWARE if hw.get("rx_gain_db") is not None else UNSUPPORTED),
        "buffer_overflows": _m(hw.get("overflows"), "count",
                               HARDWARE if hw.get("overflows") is not None else UNSUPPORTED,
                               "" if hw.get("overflows") is not None else "the source does not report overflows"),
        "dropped_samples": _m(hw.get("dropped_samples"), "count",
                              MEASURED if hw.get("dropped_samples") is not None else UNSUPPORTED),
        "device_reconnects": _m(hw.get("reconnects"), "count",
                                MEASURED if hw.get("reconnects") is not None else UNSUPPORTED),
        "hardware_temperature_c": _m(hw.get("temperature_c"), "degC",
                                     HARDWARE if hw.get("temperature_c") is not None else UNSUPPORTED),
    }
    doc = {"schema": SCHEMA, "time": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds"),
           "label": label, "source": source, "metrics": metrics}
    if activity is not None:
        doc["channel"] = activity.report()
    return doc


def signal_report(rx) -> dict:
    """The gateway's SignalReport fields (radio/base.py), from the last burst."""
    b = rx.burst_summary()
    return {"rssi_dbm": None, "level_dbfs": b["peak_channel_dbfs"], "snr_db": b["cnr_est_db"],
            "above_floor_db": b["cnr_est_db"], "fec_corrected": None}


def validate(doc: dict) -> list[str]:
    """Structural check of a telemetry document (for tests and for the gateway's CI)."""
    errs = []
    if doc.get("schema") != SCHEMA:
        errs.append("schema")
    for k, v in (doc.get("metrics") or {}).items():
        if set(v) - {"value", "unit", "kind", "note"} or "kind" not in v or "unit" not in v:
            errs.append(f"{k}: fields")
        elif v["kind"] not in (MEASURED, ESTIMATED, REFERENCE, HARDWARE, UNSUPPORTED):
            errs.append(f"{k}: kind")
        elif v["kind"] == UNSUPPORTED and v["value"] is not None:
            errs.append(f"{k}: unsupported with a value")
        elif v["unit"] == "dBm" and v["value"] is not None:
            errs.append(f"{k}: dBm without calibration")
    try:
        json.dumps(doc)
    except (TypeError, ValueError):
        errs.append("not JSON serialisable")
    return errs
