# SPDX-License-Identifier: MIT
"""Offline voice interoperability harness: paths A-F of the Session 4 brief. SYNTHETIC / HOST labels only.

Honest scope. "Bit-exact" below means encoded Codec 2 bytes compared byte for byte (a property of framing, FEC and
the modem). PCM comparisons are objective (correlation, SNR against a direct decode, level, duration); libcodec2's
decoder is not deterministic between instances, so identical bits do not give identical PCM. No MOS, no
intelligibility score is computed or implied. Nothing transmits; nothing touches a radio, an SDR or Telegram.

  A  PCM -> Codec 2 -> PCM                                       codec and PCM format
  B  PCM -> Codec 2 -> M17 stream payloads -> Codec 2 -> PCM     framing, frame numbering, EOS, loss handling
  C  ... -> synthetic IQ -> M17 receiver -> Codec 2 -> PCM       modem + FEC + assembler, CNR sweep
  D  OGG/Opus -> PCM -> Codec 2 -> M17 -> IQ -> receiver -> PCM -> OGG/Opus      the full gateway voice path
  E  Codec 2 golden vectors (reference and radio fixed-point) -> M17 -> IQ -> receiver: bit-exact comparison
  F  gateway-generated payloads -> radio fixed-point decoder (c2fx / c2x1600, the code the DM32 firmware compiles)
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import platform
import resource
import time

import numpy as np

from . import audio, bridge, playout, streamcodec

REPO = pathlib.Path(__file__).resolve().parents[2]
DURATIONS = (1, 5, 10, 15, 30)
LABEL_SYNTH, LABEL_HOST = "SYNTHETIC", "HOST"


def _rss_mb() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)


def _cpu() -> float:
    r = resource.getrusage(resource.RUSAGE_SELF)
    return r.ru_utime + r.ru_stime


class Timer:
    def __enter__(self):
        self.t0, self.c0 = time.perf_counter(), _cpu()
        return self

    def __exit__(self, *a):
        self.wall = time.perf_counter() - self.t0
        self.cpu = _cpu() - self.c0

    def d(self, media_s: float | None = None) -> dict:
        out = {"wall_ms": round(self.wall * 1000, 1), "cpu_ms": round(self.cpu * 1000, 1), "rss_mb": _rss_mb()}
        if media_s:
            out["realtime_factor"] = round(media_s / max(self.wall, 1e-9), 1)
        return out


def fixture_pcm(seconds: float, seed: int = 1) -> np.ndarray:
    from m17link.voice_msg import synthetic_speech
    return synthetic_speech(seconds, seed=seed)


def make_fixtures(outdir: str | os.PathLike, durations=DURATIONS) -> dict:
    """Deterministic reference recordings (synthetic speech-like signal, `voice_msg.synthetic_speech`): WAV + OGG."""
    out = pathlib.Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    man = {}
    for d in durations:
        pcm = fixture_pcm(d)
        wav = audio.pcm_to_wav(pcm)
        (out / f"ref_{d}s.wav").write_bytes(wav)
        try:
            ogg = audio.pcm_to_ogg_opus(pcm)
            (out / f"ref_{d}s.ogg").write_bytes(ogg)
        except audio.AudioError:
            ogg = b""
        man[f"{d}s"] = {"pcm_sha256": hashlib.sha256(pcm.tobytes()).hexdigest(), "wav_bytes": len(wav),
                        "ogg_bytes": len(ogg), "label": LABEL_SYNTH}
    (out / "MANIFEST.json").write_text(json.dumps(man, indent=2))
    return man


def _snr_db(ref: np.ndarray, test: np.ndarray) -> float | None:
    n = min(len(ref), len(test))
    e = ref[:n].astype(np.float64) - test[:n]
    p = float(np.mean(ref[:n].astype(np.float64) ** 2))
    return None if not np.any(e) else round(float(10 * np.log10(p / max(np.mean(e ** 2), 1e-9))), 1)


def _pcm_cmp(ref: np.ndarray, test: np.ndarray) -> dict:
    """lsd_db is the primary objective figure. waveform_corr/snr_db are only meaningful between two decodes of the
    SAME bits (a vocoder output is not waveform-aligned with its input; low values there are normal)."""
    c = audio.best_lag_correlation(ref, test)
    return {"ref_s": round(len(ref) / 8000, 3), "test_s": round(len(test) / 8000, 3),
            "lsd_db": audio.log_spectral_distance_db(ref, test),
            "waveform_corr": c["corr"], "lag": c["lag"], "snr_db": _snr_db(ref, test),
            "centroid_ref_hz": audio.spectral_centroid_hz(ref), "centroid_test_hz": audio.spectral_centroid_hz(test)}


# ---- A ---------------------------------------------------------------------------------------------------------------
def path_a(seconds: float = 5, modes=(3200, 1600)) -> dict:
    from m17link.voice_msg import Codec2
    c2, pcm, res = Codec2(), fixture_pcm(seconds), {}
    for m in modes:
        with Timer() as te:
            bits = c2.encode(pcm, m)
        with Timer() as td:
            back = c2.decode(bits, m)
        res[str(m)] = {"codec_bytes": len(bits), "bytes_per_second": round(len(bits) / seconds, 1),
                       "expected_bytes_per_second": 400 if m == 3200 else 200,
                       "encode": te.d(seconds), "decode": td.d(seconds), "pcm": _pcm_cmp(pcm, back),
                       "levels": audio.analyze(back)}
    return {"path": "A", "label": LABEL_HOST, "seconds": seconds, "modes": res}


# ---- B ---------------------------------------------------------------------------------------------------------------
def path_b(seconds: float = 5, mode: int = 3200) -> dict:
    """Framing only (no RF): bit-exact payload round trip, plus every loss pattern the playout buffer must survive."""
    from m17link.voice_msg import Codec2
    pcm = fixture_pcm(seconds)
    pays = streamcodec.encode_clip(pcm, mode)
    direct = Codec2().encode(pcm, mode)
    cat = b"".join(p if mode == 3200 else p[:8] for p in pays)
    n = len(pays)
    out = {"path": "B", "label": LABEL_HOST, "mode": mode, "payloads": n, "air_seconds": round(0.040 * (n + 3), 3),
           "bits_equal_one_shot_encoder": cat[:len(direct)] == direct and len(cat) - len(direct) < 16,
           "scenarios": {}}
    ref = streamcodec.decode_payloads(list(pays), mode)

    def scenario(name, frames):
        r = bridge.to_telegram(frames, mode)
        out["scenarios"][name] = {"seconds": r.seconds, "stats": r.stats, "pcm": _pcm_cmp(ref, r.pcm)}

    clean = list(enumerate(pays))
    scenario("clean", clean)
    f = list(clean)
    del f[n // 3]
    del f[2 * n // 3]
    scenario("two_missing", f)
    f = list(clean)
    f.insert(10, f[9])
    scenario("one_duplicate", f)
    f = list(clean)
    f[20], f[21] = f[21], f[20]
    scenario("one_swap", f)
    f = list(clean)
    for i in range(30, 36):
        f[i] = None
    scenario("burst_6_missing_240ms", [x for x in f if x])
    scenario("interrupted_half", clean[: n // 2])
    return out


# ---- C / D / E ---------------------------------------------------------------------------------------------------------
def _iq_roundtrip(payload_codec: bytes, mode: int, cnr_db: float | None = 30, seed: int = 1,
                  rate: float = 250_000.0, offset_hz: float = 50_000.0) -> dict:
    """Codec bits -> M17 -> synthetic IQ -> channel -> ModemReceiver -> assembled frames (number -> payload)."""
    from m17link_sdr import channel, voice as V
    from m17link_sdr.modem_rx import ModemReceiver
    z, nframes = V.stream_iq(payload_codec, mode, rate=rate, offset_hz=offset_hz)
    lead = np.zeros(int(0.2 * rate), np.complex64)
    z = np.concatenate([lead, z, lead])
    if cnr_db is not None:
        z = channel.apply(z, rate, channel.Impairments(cnr_db=cnr_db), seed=seed, signal_power=0.09)
    asm = V.VoiceAssembler()
    rx = ModemReceiver(rate, offset_hz, label="SYNTHETIC", on_event=asm.event)
    with Timer() as t:
        for c in channel.chunks(z, "variable", seed=seed):
            rx.feed(c)
        rx.flush()
        asm.flush()
    rx.close()
    sig_s = len(z) / rate
    res = {"frames_sent": nframes, "streams": len(asm.done), "iq_seconds": round(sig_s, 3), "decode": t.d(sig_s)}
    if asm.done:
        s = max(asm.done, key=lambda x: x.span)
        res["frames"] = dict(s.frames)
        res["assembler"] = s.stats()
    else:
        res["frames"], res["assembler"] = {}, {}
    return res


def _compare_frames(sent: list[bytes], got: dict) -> dict:
    exact = sum(1 for i, p in enumerate(sent) if got.get(i) == p)
    wrong = sum(1 for i, p in enumerate(sent) if i in got and got[i] != p)
    return {"sent": len(sent), "received": len(got), "bit_exact": exact, "received_but_wrong": wrong,
            "missing": len(sent) - len(got), "frame_loss_pct": round(100 * (len(sent) - exact) / max(len(sent), 1), 2)}


def path_c(seconds: float = 3, mode: int = 3200, cnrs=(None, 20, 14, 10, 8)) -> dict:
    """PCM -> C2 -> M17 -> IQ -> receiver -> C2 -> PCM across channel quality. Payload exactness and PCM similarity."""
    from m17link.voice_msg import Codec2
    from m17link_sdr import voice as V
    pcm = fixture_pcm(seconds)
    pays = streamcodec.encode_clip(pcm, mode)
    codec = b"".join(p if mode == 3200 else p[:8] for p in pays)
    ref = streamcodec.decode_payloads(list(pays), mode)
    sent = V.frame_payloads(codec, mode)
    rows = {}
    for cnr in cnrs:
        r = _iq_roundtrip(codec, mode, cnr)
        got = r.pop("frames")
        pairs = sorted(got.items())
        row = {"iq": {k: v for k, v in r.items() if k != "assembler"}, "frames": _compare_frames(sent, got)}
        if pairs and bridge:
            try:
                call = bridge.to_telegram(pairs, mode, min_seconds=0.0)
                row["pcm"] = _pcm_cmp(ref, call.pcm)
                row["playout"] = call.stats
            except bridge.VoiceRejected as e:
                row["pcm"] = {"rejected": e.reason}
        rows["clean" if cnr is None else f"cnr_{cnr}dB"] = row
    return {"path": "C", "label": LABEL_SYNTH, "mode": mode, "seconds": seconds, "rows": rows}


def path_d(seconds: float = 5, mode: int = 3200, cnr_db: float = 20) -> dict:
    """The gateway voice path both ways, with an RF stage in the middle (synthetic IQ)."""
    from m17link_sdr import voice as V
    src_pcm = fixture_pcm(seconds)
    with Timer() as t_ogg_in:
        ogg_in = audio.pcm_to_ogg_opus(src_pcm)
    with Timer() as t_plan:
        plan = bridge.to_radio(ogg_in, mode)
    codec = b"".join(p if mode == 3200 else p[:8] for p in plan.payloads)
    r = _iq_roundtrip(codec, mode, cnr_db)
    got = r.pop("frames")
    with Timer() as t_back:
        call = bridge.to_telegram(sorted(got.items()), mode)
    plan_pcm = audio.decode_to_pcm(ogg_in)
    back_pcm = audio.decode_to_pcm(call.ogg)
    return {"path": "D", "label": LABEL_SYNTH, "mode": mode, "cnr_db": cnr_db, "seconds_in": seconds,
            "ogg_in_bytes": len(ogg_in), "ogg_out_bytes": len(call.ogg), "plan": plan.report(),
            "frames": _compare_frames(V.frame_payloads(codec, mode), got), "seconds_out": call.seconds,
            "duration_delta_ms": round((call.seconds - plan.seconds) * 1000, 1), "playout": call.stats,
            "pcm_vs_source": _pcm_cmp(plan_pcm, back_pcm), "levels_out": audio.analyze(back_pcm),
            "latency": {"ogg_encode": t_ogg_in.d(), "to_radio": t_plan.d(seconds), "iq_decode": r["decode"],
                        "to_telegram": t_back.d(call.seconds)},
            "ogg_decodes_cleanly": len(back_pcm) > 0}


def path_e(modes=(3200, 1600), kinds=("ref", "fx"), cnr_db: float | None = 30) -> dict:
    """The stored Codec 2 golden vectors (`tools/audio-lab`) pushed through framing and the synthetic RF path.
    Bit-exact comparison of every received payload against the framed vector."""
    from m17link_sdr import voice as V
    gv = json.loads((REPO / "tools/audio-lab/audiolab/golden_vectors.json").read_text())["vectors"]
    rows = {}
    for kind in kinds:
        for m in modes:
            e = gv.get(f"{kind}-{m}") or {}
            if not e.get("bits_hex"):
                rows[f"{kind}-{m}"] = {"skipped": "vector not present"}
                continue
            bits = bytes.fromhex(e["bits_hex"])
            ok_sha = hashlib.sha256(bits).hexdigest() == e["bits_sha256"]
            r = _iq_roundtrip(bits, m, cnr_db)
            got = r.pop("frames")
            cmpf = _compare_frames(V.frame_payloads(bits, m), got)
            rows[f"{kind}-{m}"] = {"vector_sha256_ok": ok_sha, "codec_bytes": len(bits), **cmpf,
                                   "bit_exact_all": cmpf["bit_exact"] == cmpf["sent"]}
    return {"path": "E", "label": LABEL_SYNTH, "cnr_db": cnr_db, "rows": rows}


def path_f(seconds: float = 5, modes=(3200, 1600)) -> dict:
    """Gateway-generated payloads decoded by the radio's fixed-point codec (c2fx 3200, c2x1600): the code the DM32
    firmware compiles, built on the host (`tools/audio-lab/build_native.sh`). Does not execute on the radio."""
    import sys
    sys.path.insert(0, str(REPO / "tools/audio-lab"))
    try:
        from audiolab import codecs as L
        sess_probe = L.open_session(3200, "radio-fx")
        sess_probe.close()
    except Exception as e:  # noqa: BLE001
        return {"path": "F", "label": LABEL_HOST, "blocked": f"radio-fx backend unavailable: {e}"}
    pcm = fixture_pcm(seconds)
    res = {}
    for m in modes:
        pays = streamcodec.encode_clip(pcm, m)
        codec = b"".join(p if m == 3200 else p[:8] for p in pays)
        ref = streamcodec.decode_payloads(list(pays), m)
        s = L.open_session(m, "radio-fx")
        try:
            step = 8
            with Timer() as t:
                fx = np.concatenate([s.decode(codec[i:i + step]) for i in range(0, len(codec), step)])
            enc = L.open_session(m, "radio-fx")
            try:
                spf = enc.spf
                fx_bits = b"".join(enc.encode(pcm[i:i + spf]) for i in range(0, len(pcm) - spf + 1, spf))
            finally:
                enc.close()
        finally:
            s.close()
        n = min(len(codec), len(fx_bits))
        same = sum(1 for i in range(0, n, 8) if fx_bits[i:i + 8] == codec[i:i + 8])
        res[str(m)] = {"label": s.label, "fx_decode_samples": len(fx), "fx_decode_seconds": round(len(fx) / 8000, 3),
                       "decode": t.d(seconds), "pcm_fx_vs_reference_decoder": _pcm_cmp(ref, fx),
                       "levels_fx": audio.analyze(fx),
                       "encoder_cross": {"frames_compared": n // 8, "frames_identical_fx_vs_reference": same,
                                         "pct_identical": round(100 * same / max(n // 8, 1), 1),
                                         "note": "c2fx is a fixed-point port; identical bytes are NOT required for "
                                                 "interoperability (both encoders emit valid Codec 2 frames)"}}
    return {"path": "F", "label": LABEL_HOST + " (fixed-point code built on PC, not run on the radio)", "modes": res}


def run_all(outdir: str | os.PathLike, quick: bool = False) -> dict:
    out = pathlib.Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    rep = {"tool": "m17link_dv.harness", "python": platform.python_version(), "machine": platform.machine(),
           "cpus": os.cpu_count(), "quick": quick, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "ffmpeg": bool(audio.ffmpeg()), "paths": {}}
    sec = 2 if quick else 5
    steps = {"A": lambda: path_a(sec), "B": lambda: path_b(sec), "C": lambda: path_c(2 if quick else 3, cnrs=(None, 14) if quick else (None, 20, 14, 10, 8)),
             "D": lambda: path_d(sec), "E": lambda: path_e(), "F": lambda: path_f(sec)}
    for k, fn in steps.items():
        try:
            rep["paths"][k] = fn()
        except Exception as e:  # noqa: BLE001 - a failing path is a result, not a crash
            rep["paths"][k] = {"path": k, "error": f"{type(e).__name__}: {e}"}
    rep["durations"] = {}
    for d in ((1, 5) if quick else DURATIONS):
        try:
            rep["durations"][f"{d}s"] = duration_case(d)
        except Exception as e:  # noqa: BLE001
            rep["durations"][f"{d}s"] = {"error": f"{type(e).__name__}: {e}"}
    (out / "report.json").write_text(json.dumps(rep, indent=1, default=str))
    return rep


def duration_case(seconds: int, mode: int = 3200) -> dict:
    """One recording length through the bridge and back (no RF): sizes, latency, concealment, duration error."""
    pcm = fixture_pcm(seconds)
    ogg = audio.pcm_to_ogg_opus(pcm)
    with Timer() as t1:
        plan = bridge.to_radio(ogg, mode, max_seconds=30.0)
    with Timer() as t2:
        call = bridge.to_telegram(list(enumerate(plan.payloads)), mode)
    return {"ogg_bytes": len(ogg), "frames": plan.frames, "air_s": round(plan.air_seconds, 2),
            "out_s": call.seconds, "duration_error_ms": round((call.seconds - seconds) * 1000, 1),
            "to_radio": t1.d(seconds), "to_telegram": t2.d(call.seconds), "playout": call.stats,
            "peak_memory_model_bytes": playout.PlayoutBuffer(3).capacity_bytes}
