# SPDX-License-Identifier: MIT
"""Lab pipeline: source -> 8 kHz -> optional processing -> Codec 2 3200 and 1600 -> measurements -> export."""
from __future__ import annotations

import datetime as _dt
import html
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import CODEC_RATE, __version__
from . import metrics as M
from . import processing as P
from .codecs import FRAME_SAMPLES, MODES, platform_summary, run_codec
from .resample import resample
from .wavio import Audio, write_wav

LAB = Path(__file__).resolve().parents[1]
DEFAULT_RESULTS = LAB / "results"
TRACK_TITLES = {
    "source": ("Original (full band)", "מקור (פס מלא)"),
    "original": ("Original at 8 kHz (codec input)", "מקור ב-8 kHz (כניסת הקודק)"),
    "processed": ("Processed input (no codec)", "כניסה מעובדת (ללא קודק)"),
    "c3200": ("Codec 2 3200", "Codec 2 3200"),
    "c1600": ("Codec 2 1600", "Codec 2 1600"),
}


@dataclass
class Track:
    id: str
    samples: np.ndarray
    rate: int
    info: dict = field(default_factory=dict)


@dataclass
class Analysis:
    name: str
    source: Audio
    tracks: dict[str, Track]
    report: dict


def safe_name(name: str, limit: int = 60) -> str:
    """A file-name-safe version of a user's file name; keeps Hebrew and other letters, drops what Windows forbids."""
    stem = Path(name).stem if name else "recording"
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem).strip(" .")
    return (stem or "recording")[:limit]


def warnings_for(desc: dict, label: str) -> list[dict]:
    w = []
    if desc.get("empty"):
        w.append({"level": "error", "code": "empty", "text": f"{label}: the recording is empty"})
        return w
    if desc.get("silent"):
        w.append({"level": "warn", "code": "silent", "text": f"{label}: the recording is silent (below -80 dBFS)"})
        return w
    if desc["clipping_pct"] >= 0.1 or desc["clip_runs"] > 0:
        w.append({"level": "warn", "code": "clipping",
                  "text": f"{label}: {desc['clipping_pct']:.2f} % of samples are at full scale "
                          f"({desc['clip_runs']} clipped runs). Lower the input level"})
    if desc["active_rms_dbfs"] is not None and desc["active_rms_dbfs"] < -40:
        w.append({"level": "warn", "code": "low_level",
                  "text": f"{label}: very low level ({desc['active_rms_dbfs']:.1f} dBFS active)"})
    if desc["snr_estimate_db"] < 15:
        w.append({"level": "info", "code": "noisy",
                  "text": f"{label}: estimated speech-to-noise {desc['snr_estimate_db']:.1f} dB (noisy input)"})
    if abs(desc["dc_offset"]) > 0.01:
        w.append({"level": "info", "code": "dc", "text": f"{label}: DC offset {desc['dc_offset']:+.3f}"})
    return w


def _timing(ns: np.ndarray) -> dict:
    if ns.size == 0:
        return {}
    us = ns / 1e3
    return {"mean_us": round(float(us.mean()), 2), "median_us": round(float(np.median(us)), 2),
            "p95_us": round(float(np.percentile(us, 95)), 2), "p99_us": round(float(np.percentile(us, 99)), 2),
            "max_us": round(float(us.max()), 2), "n": int(us.size)}


def analyze(src: Audio, *, modes=MODES, backend: str = "auto", stages: list[str] | None = None,
            ui: bool = True, metrics_on: bool = True) -> Analysis:
    t_all = time.perf_counter()
    if src.samples.size == 0:
        raise ValueError("The recording is empty: there is nothing to process")
    x8 = resample(src.samples, src.rate, CODEC_RATE) if src.rate != CODEC_RATE else src.samples.copy()
    tracks = {}
    if src.rate != CODEC_RATE:
        tracks["source"] = Track("source", np.clip(src.samples, -1, 1), src.rate)
    tracks["original"] = Track("original", np.clip(x8, -1, 1), CODEC_RATE)
    stages = list(stages or [])
    proc_log = []
    codec_in = tracks["original"].samples
    if stages:
        y, proc_log = P.apply(codec_in, stages)
        tracks["processed"] = Track("processed", np.clip(y, -1, 1), CODEC_RATE)
        codec_in = tracks["processed"].samples
    runs = {}
    for m in modes:
        r = run_codec(codec_in, m, backend)
        runs[m] = r
        tracks[f"c{m}"] = Track(f"c{m}", np.clip(r.decoded, -1, 1), CODEC_RATE)
    ref = tracks["original"].samples
    rep_tracks = {}
    warns = [{"level": "info", "code": "src", "text": w} for w in src.warnings]
    for tid, tr in tracks.items():
        d = M.describe(tr.samples, tr.rate)
        entry = {"id": tid, "title": TRACK_TITLES[tid][0], "title_he": TRACK_TITLES[tid][1], "describe": d}
        if metrics_on and tid not in ("source", "original"):
            entry["compare_to_original"] = M.compare(ref, tr.samples, CODEC_RATE)
        if tid.startswith("c"):
            r = runs[int(tid[1:])]
            dur = r.frames * FRAME_SAMPLES[r.mode] / CODEC_RATE
            enc_s, dec_s = r.encode_ns.sum() / 1e9, r.decode_ns.sum() / 1e9
            entry["codec"] = {
                "mode": r.mode, "backend": r.backend, "label": r.label, "frames": r.frames,
                "frame_ms": FRAME_SAMPLES[r.mode] / 8, "bitrate_bps": r.mode, "bytes": len(r.bits),
                "payload_bytes": r.frames * 8, "pad_samples": r.pad_samples,
                "decode_failures": r.decode_failures, "init_ms": round(r.init_ms, 3),
                "alignment_delay_ms": r.delay_samples / 8, "measured_envelope_delay_ms":
                    r.measured_delay / 8 if r.measured_delay >= 0 else None,
                "encode": _timing(r.encode_ns), "decode": _timing(r.decode_ns),
                "processing_ms": round((enc_s + dec_s) * 1e3, 2),
                "realtime_factor": round(dur / (enc_s + dec_s), 1) if enc_s + dec_s > 0 else None,
                "algorithmic_latency_ms": FRAME_SAMPLES[r.mode] / 8 + r.delay_samples / 8,
            }
            if r.decode_failures:
                warns.append({"level": "error", "code": "decode_failure",
                              "text": f"Codec 2 {r.mode}: {r.decode_failures} frame(s) failed to decode"})
        if ui:
            entry["waveform"] = M.waveform_summary(tr.samples)
            entry["spectrogram"] = M.spectrogram(tr.samples, tr.rate)
        rep_tracks[tid] = entry
        if tid in ("original", "c3200", "c1600", "processed"):
            warns += warnings_for(d, entry["title"])
    report = {
        "schema": "m17link.audiolab.report.v1",
        "evidence": "HOST",
        "note": "Desktop processing only. Not RF, not the radio's audio path, not a listening test, not a MOS.",
        "lab_version": __version__,
        "created": _dt.datetime.now().isoformat(timespec="seconds"),
        "source": {"name": src.name, "rate": src.rate, "channels": src.channels, "format": src.source_format,
                   "duration_s": round(src.duration, 3), "resampled_to": CODEC_RATE},
        "processing": {"stages": [s for s in P.ORDER if s in stages], "log": proc_log},
        "backend": backend,
        "tracks": rep_tracks,
        "warnings": warns,
        "environment": platform_summary(),
        "elapsed_ms": round((time.perf_counter() - t_all) * 1e3, 1),
    }
    return Analysis(name=src.name, source=src, tracks=tracks, report=report)


# ------------------------------------------------------------------------------------------------ export
EXPORT_NAMES = {"source": "original_fullband.wav", "original": "original.wav", "processed": "processed_input.wav",
                "c3200": "codec2_3200.wav", "c1600": "codec2_1600.wav"}


def export(an: Analysis, results_dir: Path | None = None, *, bits: dict[int, bytes] | None = None) -> Path:
    base = Path(results_dir or DEFAULT_RESULTS)
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = base / f"{stamp}_{safe_name(an.name)}"
    i = 1
    while out.exists():
        out = base / f"{stamp}_{safe_name(an.name)}_{i}"
        i += 1
    out.mkdir(parents=True)
    for tid, tr in an.tracks.items():
        write_wav(out / EXPORT_NAMES[tid], tr.samples, tr.rate)
    slim = json.loads(json.dumps(an.report))
    for t in slim["tracks"].values():
        t.pop("waveform", None)
        t.pop("spectrogram", None)
    (out / "report.json").write_text(json.dumps(slim, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "report.md").write_text(report_markdown(slim), encoding="utf-8")
    (out / "report.html").write_text(report_html(slim, an), encoding="utf-8")
    return out


def _f(v, unit=""):
    return "–" if v is None else f"{v}{unit}"


def report_rows(rep: dict) -> list[list[str]]:
    rows = [["Track", "Peak dBFS", "Active RMS dBFS", "Clipping %", "SNR est. dB", "STOI", "LSD dB", "Envelope r",
             "Enc+dec ms", "x real time"]]
    for t in rep["tracks"].values():
        d, c, k = t["describe"], t.get("compare_to_original", {}), t.get("codec", {})
        rows.append([t["title"], _f(d.get("peak_dbfs")), _f(d.get("active_rms_dbfs")), _f(d.get("clipping_pct")),
                     _f(d.get("snr_estimate_db")), _f(c.get("stoi")), _f(c.get("lsd_db")), _f(c.get("envelope_corr")),
                     _f(k.get("processing_ms")), _f(k.get("realtime_factor"))])
    return rows


def report_markdown(rep: dict) -> str:
    rows = report_rows(rep)
    md = [f"# Audio lab report: {rep['source']['name']}", "",
          f"Evidence: **{rep['evidence']}**. {rep['note']}", "",
          f"Source: {rep['source']['format']}, {rep['source']['rate']} Hz, {rep['source']['channels']} ch, "
          f"{rep['source']['duration_s']} s. Processing: {', '.join(rep['processing']['stages']) or 'none'}.", "",
          "| " + " | ".join(rows[0]) + " |", "|" + "---|" * len(rows[0])]
    md += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    md += ["", "## Codec runs", ""]
    for t in rep["tracks"].values():
        k = t.get("codec")
        if k:
            md.append(f"- {k['label']}: {k['frames']} frames, {k['payload_bytes']} B payload, encode median "
                      f"{k['encode'].get('median_us')} µs / p99 {k['encode'].get('p99_us')} µs, decode median "
                      f"{k['decode'].get('median_us')} µs / p99 {k['decode'].get('p99_us')} µs per frame, "
                      f"decode failures {k['decode_failures']}, alignment {k['alignment_delay_ms']} ms.")
    if rep["warnings"]:
        md += ["", "## Warnings", ""] + [f"- [{w['level']}] {w['text']}" for w in rep["warnings"]]
    md += ["", f"Environment: {rep['environment']}", ""]
    return "\n".join(md)


def _svg_wave(x: np.ndarray, w: int = 900, h: int = 90, color: str = "#4fc3f7") -> str:
    s = M.waveform_summary(x, w // 2)
    n = len(s["min"])
    pts = []
    for i in range(n):
        X = i * w / max(n - 1, 1)
        pts.append(f"M{X:.1f},{h / 2 - s['max'][i] * h / 2:.1f}L{X:.1f},{h / 2 - s['min'][i] * h / 2:.1f}")
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" height="{h}" style="background:#11161c">'
            f'<path d="{"".join(pts)}" stroke="{color}" stroke-width="1.2"/></svg>')


def report_html(rep: dict, an: Analysis | None = None) -> str:
    rows = report_rows(rep)
    th = "".join(f"<th>{html.escape(c)}</th>" for c in rows[0])
    trs = "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in r) + "</tr>" for r in rows[1:])
    waves = ""
    if an is not None:
        colors = {"source": "#90a4ae", "original": "#4fc3f7", "processed": "#ba68c8", "c3200": "#81c784",
                  "c1600": "#ffb74d"}
        for tid, tr in an.tracks.items():
            waves += f"<h3>{html.escape(TRACK_TITLES[tid][0])}</h3>{_svg_wave(tr.samples, color=colors[tid])}"
    warn = "".join(f"<li class='{w['level']}'>{html.escape(w['text'])}</li>" for w in rep["warnings"])
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Audio lab report</title>
<style>body{{background:#0d1117;color:#e6edf3;font:14px system-ui,sans-serif;margin:24px}}table{{border-collapse:collapse}}
td,th{{border:1px solid #30363d;padding:4px 8px}}th{{background:#161b22}}.warn{{color:#ffb74d}}.error{{color:#ef5350}}
.note{{color:#8b949e}}</style></head><body>
<h1>Audio lab report: {html.escape(rep['source']['name'])}</h1>
<p class="note">Evidence: {rep['evidence']}. {html.escape(rep['note'])}</p>
<p>Source: {html.escape(rep['source']['format'])}, {rep['source']['rate']} Hz, {rep['source']['channels']} ch,
{rep['source']['duration_s']} s. Processing: {html.escape(', '.join(rep['processing']['stages']) or 'none')}.</p>
<table><tr>{th}</tr>{trs}</table>{waves}<h2>Warnings</h2><ul>{warn or '<li>none</li>'}</ul>
<p class="note">Generated by the M17Link audio lab {rep['lab_version']} on {rep['created']}.
Environment: {html.escape(json.dumps(rep['environment']))}</p></body></html>"""
