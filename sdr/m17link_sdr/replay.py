# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Deterministic IQ replay and bounded recording for the laboratory.

* :func:`replay` reads a SigMF or raw recording through ``sources.FileSource`` and re-delivers it as
  ``sources.Block`` objects: paced in real time, accelerated by a factor, or as fast as possible; in fixed or
  (seeded) variable chunk sizes; optionally with simulated discontinuities (samples dropped at given positions, the
  next block flagged ``gap=True``). In the non-real-time modes the block timestamps are virtual (start + samples /
  rate), so two replays with the same arguments produce identical blocks and identical decoder output.
* :func:`replay_decode` runs a replay through the baseline or the improved receiver.
* :func:`write_sigmf` writes IQ with the extended metadata and a hard size bound; :func:`record` records from any
  ``IqSource`` with a time and a size bound (through ``recorder.IqRecorder``).

A replay of a LIVE recording is labelled REPLAY, of a synthetic one SYNTHETIC (from the SigMF metadata). Nothing
here transmits, and recordings are receive-only artefacts.
"""
from __future__ import annotations

import datetime
import json
import pathlib
import time
from typing import Iterator

import numpy as np

from . import __version__
from .sources import Block, FileSource

DEFAULT_MAX_BYTES = 512 * 1024 ** 2


def _sizes(chunk, seed: int):
    if chunk == "variable":
        rng = np.random.default_rng(seed)
        choices = [1, 7, 64, 255, 1000, 4096, 16384, 50_000, 131_072]
        while True:
            yield int(rng.choice(choices))
    else:
        n = int(chunk)
        if n < 1:
            raise ValueError("chunk must be >= 1 or 'variable'")
        while True:
            yield n


def replay(path, *, mode: str = "fast", factor: float = 1.0, chunk: int | str = 50_000, seed: int = 0,
           drops: list[tuple[int, int]] | None = None, max_seconds: float | None = None,
           source: FileSource | None = None) -> Iterator[Block]:
    """Yield Blocks from a recording. mode: "fast" (no pacing), "realtime" (factor 1), "accelerated" (factor > 0
    times real time). drops: (input sample position, number of samples) removed from the stream; the block after a
    drop has gap=True."""
    if mode not in ("fast", "realtime", "accelerated"):
        raise ValueError(f"unknown replay mode {mode!r}")
    if mode == "realtime":
        factor = 1.0
    if mode == "accelerated" and not factor > 0:
        raise ValueError("factor must be > 0")
    src = source or FileSource(str(path))
    if source is None:
        src.open()
    rate = src.rate
    limit = int(max_seconds * rate) if max_seconds else None
    drops = sorted(drops or [])
    sizes = _sizes(chunk, seed)
    buf = np.zeros(0, np.complex64)
    pos_in = 0           # input samples consumed from the file (drops included)
    emitted = 0          # samples delivered
    gap_pending = False
    eof = False
    t_start = time.time()
    try:
        while True:
            want = next(sizes)
            while len(buf) < want and not eof:
                try:
                    b = src.read()
                    buf = np.concatenate([buf, b.z]) if len(buf) else b.z
                except EOFError:
                    eof = True
            if limit is not None:
                room = limit - pos_in
                if room <= 0:
                    return
                buf = buf[:room] if len(buf) > room else buf
            if not len(buf):
                return
            take = min(want, len(buf))
            z = buf[:take]
            buf = buf[take:]
            # cut out any drop inside [pos_in, pos_in + take)
            seg_start = pos_in
            pos_in += take
            pieces, cur, gap_at_start = [], 0, gap_pending
            gap_pending = False
            while drops and drops[0][0] < pos_in:
                p, n = drops[0]
                rel = max(0, p - seg_start)
                if rel > cur:
                    pieces.append((z[cur:rel], gap_at_start))
                    gap_at_start = False
                skip_end = rel + n
                if skip_end <= take:
                    cur = skip_end
                    drops.pop(0)
                    gap_at_start = True
                else:
                    # the drop continues into the next chunk: shorten it and stop here
                    drops[0] = (pos_in, skip_end - take)
                    cur = take
                    gap_pending = True
                    break
            if cur < take:
                pieces.append((z[cur:], gap_at_start))
            elif gap_at_start:
                gap_pending = True
            for zz, gap in pieces:
                if not len(zz):
                    continue
                emitted += len(zz)
                if mode != "fast":
                    due = t_start + emitted / rate / factor
                    d = due - time.time()
                    if d > 0:
                        time.sleep(d)
                wall = time.time() if mode != "fast" else t_start + emitted / rate
                yield Block(np.ascontiguousarray(zz, np.complex64), wall, gap=gap)
            if eof and not len(buf):
                return
    finally:
        if source is None:
            src.close()


def replay_decode(path, receiver: str = "modem", *, rx_kw: dict | None = None, **replay_kw) -> dict:
    """Replay a recording through a receiver. Returns messages, stage summary, discontinuities and (for the modem
    receiver) its measurements."""
    from .decoder import Decoder
    from .modem_rx import ModemReceiver
    src = FileSource(str(path))
    src.open()
    msgs: list[dict] = []
    off = replay_kw.pop("offset_hz", None)
    if off is None:
        meta = _meta_of(path)
        off = float(meta.get("global", {}).get("m17link:offset_hz", 0.0) or 0.0)

    def on_message(m):
        msgs.append({"text": m.text, "src": m.src, "dst": m.dst, "kind": m.kind, "sample": m.sample,
                     "level_dbfs": m.level_dbfs, "label": m.label})

    cls = {"modem": ModemReceiver, "baseline": Decoder}[receiver]
    rx = cls(src.rate, off, label=src.label, frequency_hz=src.centre_hz, on_message=on_message, **(rx_kw or {}))
    blocks = gaps = 0
    t0 = time.perf_counter()
    try:
        for b in replay(path, source=src, **replay_kw):
            if b.gap:
                rx.discontinuity("gap")
                gaps += 1
            rx.feed(b.z, b.wall)
            blocks += 1
        rx.flush()
    finally:
        src.close()
    proc = time.perf_counter() - t0
    stages = rx.stages if receiver == "modem" else rx.stages
    out = {"label": src.label, "receiver": receiver, "rate_hz": src.rate, "offset_hz": off, "messages": msgs,
           "blocks": blocks, "gaps": gaps, "stages": stages.summary(), "counters": dict(stages.c),
           "samples": src.stats["samples"], "proc_s": round(proc, 4)}
    if receiver == "modem":
        out["measurements"] = dict(rx.m)
    rx.close()
    return out


def _meta_of(path) -> dict:
    p = pathlib.Path(path)
    mp = p if p.suffix == ".sigmf-meta" else p.with_suffix(".sigmf-meta")
    try:
        return json.loads(mp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _paths(path) -> tuple[pathlib.Path, pathlib.Path]:
    p = pathlib.Path(path)
    if p.suffix in (".sigmf-meta", ".sigmf-data"):
        p = p.with_suffix("")
    return p.with_name(p.name + ".sigmf-data"), p.with_name(p.name + ".sigmf-meta")


def write_sigmf(path, z: np.ndarray, rate: float, centre_hz: float | None, *, label: str = "SYNTHETIC",
                sdr_model: str = "", device_id: str = "", gain: str | float | None = None,
                freq_correction_hz: float | None = None, notes: str = "", dropped_samples: int = 0,
                datatype: str = "ci16_le", offset_hz: float | None = None, max_bytes: int = DEFAULT_MAX_BYTES,
                overwrite: bool = False) -> pathlib.Path:
    """Write IQ (complex64, full scale 1) as SigMF with the extended metadata. Raises ValueError above max_bytes;
    never overwrites unless asked."""
    z = np.asarray(z, np.complex64)
    item = {"ci16_le": 4, "cf32_le": 8}.get(datatype)
    if item is None:
        raise ValueError("datatype must be ci16_le or cf32_le")
    size = len(z) * item
    if size > max_bytes:
        raise ValueError(f"recording would be {size} bytes, above the {max_bytes}-byte bound")
    data, meta = _paths(path)
    data.parent.mkdir(parents=True, exist_ok=True)
    clipped = 0
    with open(data, "wb" if overwrite else "xb") as f:
        if datatype == "ci16_le":
            x = z.view(np.float32) * 32768.0
            clipped = int(np.count_nonzero(np.abs(x) > 32767))
            f.write(np.clip(np.round(x), -32768, 32767).astype("<i2").tobytes())
        else:
            f.write(z.view(np.float32).astype("<f4").tobytes())
    now = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
    doc = {"global": {"core:datatype": datatype, "core:sample_rate": float(rate), "core:version": "1.0.0",
                      "core:recorder": f"M17Link SDR modem {__version__}", "core:hw": sdr_model or None,
                      "core:description": f"{label} IQ recording. Receive-only artefact: never to be transmitted.",
                      "m17link:label": label, "m17link:synthetic": label == "SYNTHETIC",
                      "m17link:device_id": device_id or None, "m17link:gain": gain,
                      "m17link:freq_correction_hz": freq_correction_hz,
                      "m17link:duration_s": round(len(z) / rate, 6), "m17link:dropped_samples": int(dropped_samples),
                      "m17link:clipped_values": clipped, "m17link:notes": notes or None,
                      "m17link:offset_hz": offset_hz,
                      "m17link:level_units": "dBFS of full scale (uncalibrated)"},
           "captures": [{"core:sample_start": 0, "core:datetime": now,
                         **({"core:frequency": float(centre_hz)} if centre_hz else {})}],
           "annotations": []}
    meta.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return meta


def record(source, path, max_seconds: float = 30.0, max_bytes: int = DEFAULT_MAX_BYTES, *, label: str | None = None,
           sdr_model: str = "", device_id: str = "", gain=None, freq_correction_hz=None, notes: str = "",
           offset_hz: float | None = None) -> dict:
    """Record from an opened ``IqSource`` into SigMF ci16 until max_seconds or max_bytes (whichever first) or the
    source ends. Uses recorder.IqRecorder (never overwrites) and adds the extended metadata afterwards."""
    from .recorder import IqRecorder, MAX_SECONDS
    lab = label or getattr(source, "label", "LIVE")
    rec = IqRecorder(path, source.rate, source.centre_hz, label=lab, max_seconds=min(max_seconds, MAX_SECONDS),
                     description=notes)
    rec.limit = min(rec.limit, max(0, int(max_bytes) // 4))
    gaps = 0
    stopped = "limit"
    try:
        while True:
            try:
                b = source.read()
            except EOFError:
                stopped = "source_end"
                break
            if b is None:
                continue
            if b.gap:
                gaps += 1
            if not rec.write(b.z):
                break
    finally:
        meta_path = rec.close()
    doc = json.loads(meta_path.read_text(encoding="utf-8"))
    g = doc["global"]
    g.update({"core:hw": sdr_model or None, "m17link:device_id": device_id or None, "m17link:gain": gain,
              "m17link:freq_correction_hz": freq_correction_hz,
              "m17link:duration_s": round(rec.samples / source.rate, 6),
              "m17link:gaps_reported": gaps, "m17link:dropped_samples": None,
              "m17link:dropped_samples_note": "the source reports gaps, not their length",
              "m17link:notes": notes or None, "m17link:offset_hz": offset_hz,
              "m17link:bounds": {"max_seconds": max_seconds, "max_bytes": max_bytes}})
    meta_path.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"meta": meta_path, "data": rec.data_path, "samples": rec.samples, "bytes": rec.samples * 4,
            "seconds": round(rec.samples / source.rate, 4), "stopped": stopped, "gaps": gaps}
