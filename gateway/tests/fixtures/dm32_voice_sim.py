# SPDX-License-Identifier: MIT
"""SIMULATION helpers for the DM32 direct-voice path (docs/post-rc1/DM32_DIRECT_VOICE.md): synthetic speech through the real
Codec 2, framed as the radio's KISS port 2 stream (LSF + 26-byte stream frames), fed to the real ``Dm32VoiceRx`` and, for the
end-to-end figures, to the real Gateway voice service. No serial port, no radio, no RF, no real Telegram."""
from __future__ import annotations

import itertools
import time
import tracemalloc

from m17link import kiss as K
from m17link.bearer import make_lsf
from m17link.client import RxLoss, RxLsf, RxStream

from m17link_vgw.audio import Codec, speech_like_pcm
from m17link_vgw.radio.dm32.voice_rx import Dm32VoiceRx

FRAME_S = 0.04
_calls = itertools.count()


class Clock:
    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


def call_frames(seconds: float, mode: int = 3200, src: str = "4X1ABC", dst: str = "GW1TST", seed: int = 1):
    """-> (codec bytes, [RxLsf, RxStream...]) for ``seconds`` of synthetic speech (the last frame carries EOS)."""
    from m17link_sdr.voice import frame_payloads
    codec = Codec().encode(speech_like_pcm(seconds, seed=seed), mode)
    payloads = frame_payloads(codec, mode)
    lsf = make_lsf(dst, src, stream=True, data_type=2 if mode == 3200 else 3)
    evs = [RxLsf(lsf)] + [RxStream(K.StreamFrame.parse(f)) for f in K.stream_frames(lsf, payloads)]
    return codec, evs


def run_rx(events, *, idle_poll_s: float | None = None, **kw):
    """Feed events to a fresh ``Dm32VoiceRx`` on a fake clock (one frame per 40 ms); optionally poll after ``idle_poll_s`` of
    silence. -> (rx, delivered RxFrames)."""
    clk, out = Clock(1000.0 + 100000.0 * next(_calls)), []          # a distinct boot time per receiver, as after a gateway restart
    rx = Dm32VoiceRx(out.append, clock=clk, wall=clk, **kw)
    for ev in events:
        clk.t += FRAME_S
        rx.feed(ev)
    if idle_poll_s is not None:
        clk.t += idle_poll_s
        rx.poll()
    return rx, out


def measure(seconds: float, mode: int, gw=None) -> dict:
    """One complete call: figures for the validation table. With ``gw`` (a Gateway) the stream also goes through the real voice
    service (Codec 2 decode + ffmpeg OGG) so duration and latency are the end-to-end ones."""
    codec, evs = call_frames(seconds, mode)
    run_rx([])                                                  # import cost out of the figures
    tracemalloc.start()
    t0 = time.perf_counter()
    rx, out = run_rx(evs)
    t_rx = time.perf_counter() - t0
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    f = out[0]
    res = {"mode": mode, "seconds": seconds, "delivered": len(out), "codec_bytes": len(f.voice_frames),
           "codec_bytes_expected": len(codec), "frames_missing": f.voice_rx["frames_missing"],
           "tail_unknown": f.voice_rx["tail_unknown"], "eos_seen": f.voice_rx["eos_seen"],
           "assembly_ms": round(t_rx * 1000, 1), "assembly_peak_kb": round(peak / 1024, 1)}
    if gw is not None:
        t0 = time.perf_counter()
        v = gw.voice.inbound(f)
        res["voice_latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)       # last frame in -> OGG stored
        res["audio_s"] = v["duration_s"]
        res["loss"] = v["loss"]
        res["has_ogg"] = v["has_audio"]
        res["src"], res["dst"] = v["station_id"], v["evidence"].get("dst")
    return res
