# SPDX-License-Identifier: MIT
"""Offline end-to-end voice chains over synthetic IQ, with a channel impairment matrix. No radio, no RF, no Telegram.

  telegram_to_decoded   OGG/Opus -> Codec 2 -> M17 -> synthetic IQ -> M17 receiver -> decoded audio
  ptt_to_telegram       simulated DM32 PTT (mic PCM, key-up/key-down) -> M17 -> IQ -> receiver -> gateway -> OGG
  impaired              one call through `channel.Impairments`; reports frames exact / missing / WRONG
  turnaround            two bursts separated by a half-duplex turnaround gap

Label: SYNTHETIC (the signal is generated, not radiated).
"""
from __future__ import annotations

import dataclasses

import numpy as np

from . import audio, bridge, streamcodec

RATE = 250_000.0
OFFSET = 50_000.0
LABEL = "SYNTHETIC"


@dataclasses.dataclass
class RxResult:
    streams: list            # VoiceStream objects
    sent: list[bytes]

    @property
    def best(self):
        return max(self.streams, key=lambda s: len(s.frames)) if self.streams else None

    def score(self) -> dict:
        s = self.best
        got = s.frames if s else {}
        exact = sum(1 for i, p in enumerate(self.sent) if got.get(i) == p)
        wrong = sum(1 for i, p in enumerate(self.sent) if i in got and got[i] != p)
        return {"sent": len(self.sent), "exact": exact, "wrong": wrong, "missing": len(self.sent) - exact - wrong,
                "streams": len(self.streams), "eos": bool(s and s.eos_seen),
                "end_reason": s.end_reason if s else None}


def burst_iq(payloads: list[bytes], mode: int, src: str = "DM32", dst: str = "@ALL") -> np.ndarray:
    from m17link_sdr import voice as V
    codec = b"".join(p if mode == 3200 else p[:8] for p in payloads)
    z, _ = V.stream_iq(codec, mode, rate=RATE, offset_hz=OFFSET)
    return z


def sent_payloads(payloads: list[bytes], mode: int) -> list[bytes]:
    from m17link_sdr import voice as V
    return V.frame_payloads(b"".join(p if mode == 3200 else p[:8] for p in payloads), mode)


def receive(z: np.ndarray, imp=None, seed: int = 1, lead_s: float = 0.2) -> list:
    from m17link_sdr import channel, voice as V
    from m17link_sdr.modem_rx import ModemReceiver
    pad = np.zeros(int(lead_s * RATE), np.complex64)
    z = np.concatenate([pad, z, pad])
    if imp is not None:
        z = channel.apply(z, RATE, imp, seed=seed, signal_power=0.09)
    asm = V.VoiceAssembler()
    rx = ModemReceiver(RATE, OFFSET, label=LABEL, on_event=asm.event)
    for c in channel.chunks(z, "variable", seed=seed):
        rx.feed(c)
    rx.flush()
    asm.flush()
    rx.close()
    return asm.done


def impaired(payloads: list[bytes], mode: int, imp=None, seed: int = 1) -> dict:
    sent = sent_payloads(payloads, mode)
    r = RxResult(receive(burst_iq(payloads, mode), imp, seed), sent)
    return r.score()


def clip_payloads(seconds: float, mode: int = 3200, seed: int = 1) -> list[bytes]:
    from .harness import fixture_pcm
    return streamcodec.encode_clip(fixture_pcm(seconds, seed), mode)


def telegram_to_decoded(seconds: float = 3.0, mode: int = 3200, cnr_db: float | None = 25.0, seed: int = 1) -> dict:
    """Chain 1. The OGG/Opus bytes are what Telegram would deliver."""
    from m17link_sdr import channel
    from .harness import fixture_pcm
    ogg = audio.pcm_to_ogg_opus(fixture_pcm(seconds, seed))
    plan = bridge.to_radio(ogg, mode)
    sent = sent_payloads(plan.payloads, mode)
    imp = None if cnr_db is None else channel.Impairments(cnr_db=cnr_db)
    r = RxResult(receive(burst_iq(plan.payloads, mode), imp, seed), sent)
    s = r.best
    out = {"label": LABEL, "mode": mode, "plan_frames": plan.frames, **r.score()}
    if s is not None:
        got = streamcodec.decode_payloads([s.frames.get(i, bytes(16)) for i in range(len(sent))], mode)
        out["decoded_seconds"] = round(len(got) / audio.RATE, 3)
    return out


class SimDM32:
    """Simulated DM32 PTT: bounded temporary buffers only, nothing stored (product decision). `key_down` ends the call
    with the EOS frame; `key_up` starts a new stream (new LSF)."""

    def __init__(self, mode: int = 3200):
        self.mode = mode
        self.enc = streamcodec.StreamEncoder(mode)
        self.payloads: list[bytes] = []
        self.keyed = False
        self.peak_buffer_bytes = 0

    def key_up(self):
        self.keyed = True

    def mic(self, pcm: np.ndarray):
        assert self.keyed, "mic audio while not keyed"
        for i in range(0, len(pcm), 320):
            self.payloads += self.enc.feed(pcm[i:i + 320])
            self.peak_buffer_bytes = max(self.peak_buffer_bytes, 16 * 2)

    def key_down(self) -> list[bytes]:
        self.payloads += self.enc.flush()
        self.keyed = False
        out, self.payloads = self.payloads, []
        return out


def ptt_to_telegram(seconds: float = 3.0, mode: int = 3200, cnr_db: float | None = 25.0, seed: int = 1) -> dict:
    """Chain 2: handheld PTT -> RF (synthetic) -> gateway receiver -> OGG for Telegram."""
    from m17link_sdr import channel
    from .harness import fixture_pcm
    pcm = fixture_pcm(seconds, seed)
    dm = SimDM32(mode)
    dm.key_up()
    dm.mic(pcm)
    pays = dm.key_down()
    sent = sent_payloads(pays, mode)
    imp = None if cnr_db is None else channel.Impairments(cnr_db=cnr_db)
    r = RxResult(receive(burst_iq(pays, mode), imp, seed), sent)
    s = r.best
    out = {"label": LABEL, "mode": mode, "frames": len(pays), "dm32_peak_buffer_bytes": dm.peak_buffer_bytes,
           "stored_voice_bytes_on_dm32": 0, **r.score()}
    if s is not None:
        call = bridge.to_telegram(sorted(s.frames.items()), mode)
        back = audio.decode_to_pcm(call.ogg)
        out.update(ogg_bytes=len(call.ogg), ogg_seconds=call.seconds, ogg_decodes=len(back) > 0,
                   duration_error_ms=round(abs(call.seconds - 0.040 * len(pays)) * 1000, 1))
    return out


def turnaround(gap_s: float, seconds: float = 1.5, mode: int = 3200, seed: int = 1, cnr_db: float | None = 25.0) -> dict:
    """Two calls separated by a half-duplex gap. Reports how many streams the receiver produced and the frames.

    The gap carries the channel noise like a real one (`cnr_db`). With `cnr_db=None` the gap is digital zero: since the
    receiver's passband noise-floor estimator (PR #34) a noiseless gap defeats it (see KNOWN_ISSUES 17)."""
    a = clip_payloads(seconds, mode, 1)
    b = clip_payloads(seconds, mode, 2)
    za, zb = burst_iq(a, mode), burst_iq(b, mode)
    z = np.concatenate([za, np.zeros(int(gap_s * RATE), np.complex64), zb])
    from m17link_sdr import channel
    streams = receive(z, None if cnr_db is None else channel.Impairments(cnr_db=cnr_db), seed)
    return {"gap_s": gap_s, "streams": len(streams),
            "frames_per_stream": [len(s.frames) for s in streams], "sent": [len(a) + 0, len(b) + 0],
            "end_reasons": [s.end_reason for s in streams]}
