# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""M17 voice streams in the SDR layer: framing, reconstruction from receiver events, loss concealment, and the
offline loopback paths. SYNTHETIC only; nothing here transmits.

Layers (kept apart on purpose, so a report says which one was tested):

  codec      Codec 2 PCM <-> bits, libcodec2 through m17link.voice_msg.Codec2 (loaded at run time).
  framing    Codec 2 bits <-> M17 stream payloads. 3200: two 8-byte codec frames (20 ms each) per 16-byte M17
             payload (40 ms), LSF data type 2. 1600: one 8-byte codec frame (40 ms) + 8 data bytes, data type 3.
  iq         M17 stream -> core synth_stream_baseband -> FM IQ -> (channel) -> ModemReceiver -> stream events.
  assembly   stream events -> per-transmission frame map (by frame number), missing / duplicate / untrusted frames,
             end of stream (EOS bit, EOT, sync loss or a timeout).

Physical interoperability with a DM32 is a different claim and is not made here.
"""
from __future__ import annotations

import dataclasses
import json
import pathlib
import time

import numpy as np

from . import channel, synth

DT_VOICE_3200, DT_VOICE_1600 = 2, 3
FRAME_S = 0.040                        # one M17 stream frame
TRUSTED_JUMP = 125       # frame slots (5 s): the longest outage inside one call that a trusted frame may bridge
UNTRUSTED_JUMP = 16      # frame slots (0.64 s): how far an untrusted frame may extend the span
MAX_LEAD = 3125          # frame slots (125 s): a first heard frame number beyond this is not read as 'the head of the call was lost'
AIR_SLACK = 12           # frame slots (0.48 s) of timing slack on top of the elapsed signal time: events of one input block share a time stamp (<= MAX_BLOCK_S) plus decode latency
CODEC2_FRAME_BYTES = 8                 # one Codec 2 frame (3200 bit/s: 20 ms; 1600 bit/s: 40 ms) is 64 bits in both modes
CODEC_FRAME_S = {3200: 0.020, 1600: 0.040}                  # airtime of one CODEC 2 frame
STREAM_FRAME_BYTES = {3200: 16, 1600: 8}                    # payload bytes of one M17 STREAM frame (always 40 ms of air)


def units(mode: int) -> dict:
    """The two frame units of a voice event, spelled out (they differ by a factor of two in 3200 mode). Every ``frames_*``
    count, ``fill`` entry and ``duration_s`` of a voice event is in M17 STREAM frames; ``codec_hex`` is Codec 2 payload."""
    return {"frames_unit": "m17_stream_frame", "stream_frame_s": FRAME_S, "stream_frame_bytes": STREAM_FRAME_BYTES[mode],
            "codec2_frame_bytes": CODEC2_FRAME_BYTES, "codec2_frame_s": CODEC_FRAME_S[mode],
            "codec2_frames_per_stream_frame": STREAM_FRAME_BYTES[mode] // CODEC2_FRAME_BYTES}
REPO = pathlib.Path(__file__).resolve().parents[2]
GOLDEN = REPO / "tools" / "audio-lab" / "audiolab" / "golden_vectors.json"


# ---- framing ----------------------------------------------------------------------------------------------------------
def frame_payloads(codec: bytes, mode: int, data: bytes = b"") -> list[bytes]:
    """Codec 2 bits -> 16-byte M17 stream payloads (the last one zero-padded)."""
    if mode == 3200:
        n = -(-len(codec) // 16)
        c = codec.ljust(n * 16, b"\x00")
        return [c[16 * i:16 * i + 16] for i in range(n)]
    if mode == 1600:
        n = -(-len(codec) // 8)
        c = codec.ljust(n * 8, b"\x00")
        d = data.ljust(n * 8, b"\x00")[: n * 8]
        return [c[8 * i:8 * i + 8] + d[8 * i:8 * i + 8] for i in range(n)]
    raise ValueError(f"unsupported Codec 2 mode {mode}")


def codec_of(payload: bytes, mode: int) -> bytes:
    return payload if mode == 3200 else payload[:8]


def stream_iq(codec: bytes, mode: int, *, src: str = "4Z5ABC", dst: str = "@ALL", can: int = 0,
              rate: float = 250_000.0, offset_hz: float = 50_000.0, amplitude: float = 0.3) -> tuple[np.ndarray, int]:
    from m17link import core
    pays = frame_payloads(codec, mode)
    dt = DT_VOICE_3200 if mode == 3200 else DT_VOICE_1600
    bb = core.synth_stream_baseband(synth.lsf(src, dst, can, stream_type=dt), b"".join(pays), len(pays))
    z = synth.to_iq(np.frombuffer(bb, np.float32).copy(), rate, offset_hz) * np.float32(amplitude)
    return z.astype(np.complex64), len(pays)


# ---- assembly -----------------------------------------------------------------------------------------------------------
@dataclasses.dataclass
class VoiceStream:
    src: str
    dst: str
    mode: int
    can: int
    started_wall: float
    frames: dict[int, bytes] = dataclasses.field(default_factory=dict)       # fn -> 16-byte payload (trusted)
    untrusted: dict[int, bytes] = dataclasses.field(default_factory=dict)    # fn -> payload with a doubtful LICH/FEC
    duplicates: int = 0
    out_of_order: int = 0
    first_fn: int | None = None
    last_fn: int | None = None
    eos_seen: bool = False
    end_reason: str = ""
    fec_corrected: list[int] = dataclasses.field(default_factory=list)
    implausible: int = 0                                                    # frames whose number could not be placed
    t_first: float | None = None                                            # signal time of the frame that started the span

    @property
    def span(self) -> int:
        if self.first_fn is None:
            return 0
        return ((self.last_fn - self.first_fn) & 0x7FFF) + 1

    def frame_map(self) -> list[str]:
        """Per frame slot from the first to the last frame number: ok / untrusted / missing."""
        out = []
        for k in range(self.span):
            fn = (self.first_fn + k) & 0x7FFF
            out.append("ok" if fn in self.frames else "untrusted" if fn in self.untrusted else "missing")
        return out

    def stats(self) -> dict:
        fm = self.frame_map()
        first = self.first_fn or 0
        lead_unknown = first > MAX_LEAD
        lead = 0 if lead_unknown else first
        return {"src": self.src, "dst": self.dst, "mode": self.mode, "frames_span": len(fm),
                "frames_ok": fm.count("ok"), "frames_untrusted": fm.count("untrusted"),
                "frames_missing": fm.count("missing"), "duplicates": self.duplicates,
                "out_of_order": self.out_of_order, "eos_seen": self.eos_seen, "end_reason": self.end_reason,
                # loss metadata (G-3): a transmission starts at frame number 0, so ``first_fn`` frames at the head were never
                # heard; the tail is only countable when the end-of-stream frame arrived (else the count is unknown)
                # INFERRED, not measured: the head is counted from the rule "a call starts at frame number 0"; a first number beyond
                # MAX_LEAD (a number that wrapped, or garbage) makes no claim: lead 0 and ``lead_unknown``
                "frames_lead_missing": lead, "lead_unknown": lead_unknown, "frames_implausible": self.implausible,
                "tail_unknown": not self.eos_seen,
                "frames_lost_min": fm.count("missing") + lead,
                "duration_s": round(len(fm) * FRAME_S, 3),
                "fec_corrected_mean": round(float(np.mean(self.fec_corrected)), 2) if self.fec_corrected else None}

    def codec_bytes(self, conceal: str = "repeat_then_mute", use_untrusted: bool = False) -> tuple[bytes, list[str]]:
        """Codec 2 bits in time order with every missing slot filled, so audio keeps its timing.

        conceal: "mute" (a zero frame; Codec 2 decodes it to near silence), "repeat_then_mute" (the previous good
        frame once, then zero frames: a short gap sounds like a held syllable, a long one goes quiet), "drop" (no
        fill: timing compresses; this is what concatenating payloads does)."""
        fill = []
        out = bytearray()
        prev: bytes | None = None
        run = 0
        per = 16 if self.mode == 3200 else 8
        for k, state in enumerate(self.frame_map()):
            fn = (self.first_fn + k) & 0x7FFF
            p = self.frames.get(fn)
            if p is None and use_untrusted:
                p = self.untrusted.get(fn)
            if p is not None:
                c = codec_of(p, self.mode)
                out += c
                prev, run = c, 0
                fill.append(state)
                continue
            run += 1
            if conceal == "drop":
                fill.append("dropped")
                continue
            if conceal == "repeat_then_mute" and prev is not None and run == 1:
                out += prev
                fill.append("repeated")
            else:
                out += bytes(per)
                fill.append("muted")
        return bytes(out), fill


class VoiceAssembler:
    """Feed it the receiver's raw events (on_event); it yields VoiceStream objects through ``on_stream``.

    Unlike concatenating every stream event's payload, frames are placed by their frame number, so a lost frame
    keeps its 40 ms slot, a repeated frame is counted once, and an untrusted frame is kept apart."""

    def __init__(self, on_stream=None, gap_s: float = 0.6, clock=None, *, on_start=None, max_s: float | None = None):
        from .decoder import lsf_fields
        self._lsf_fields = lsf_fields
        self.on_stream = on_stream
        self.on_start = on_start              # called with the VoiceStream when a call begins (its first CRC-valid LSF)
        self.max_s = max_s                    # a call is closed at this length ("max_length"): bounded memory
        self.gap_s = gap_s
        # time base: the receiver's own sample clock (signal time, s) unless a wall clock is given; offline
        # replay then behaves exactly like live reception
        self.clock = clock
        self._t = 0.0
        self.cur: VoiceStream | None = None
        self._last = 0.0
        self._lost_at: float | None = None      # sync lost: the stream may continue by late entry (LICH)
        self.done: list[VoiceStream] = []
        self.counters = {"streams": 0, "fragments_dropped": 0}

    def _now(self, d: dict | None = None) -> float:
        if self.clock is not None:
            return self.clock()
        if d is not None and d.get("sample") is not None:
            t = int(d["sample"]) / 48000.0
            self._t = t if t >= self._t - 1.0 else self._t + 1e-3   # a rebuilt decoder restarts its count
        return self._t

    def event(self, d: dict) -> None:
        ev = d.get("event")
        now = self._now(d)
        if self.cur is not None and self._lost_at is not None and now - self._lost_at > self.gap_s:
            self._close("lost")
        if ev == "lsf" and d.get("crc_ok"):
            f = self._lsf_fields(bytes.fromhex(d["lsf"]))
            if f["stream"] and f["data_type"] in (DT_VOICE_3200, DT_VOICE_1600) and f["encryption"] == 0:
                mode = 3200 if f["data_type"] == DT_VOICE_3200 else 1600
                if self.cur is not None and (self.cur.src, self.cur.dst, self.cur.mode) != (f["src"], f["dst"], mode):
                    self._close("new_lsf")
                self._lost_at = None
                if self.cur is None:
                    self.cur = VoiceStream(f["src"], f["dst"], 3200 if f["data_type"] == DT_VOICE_3200 else 1600,
                                           f["can"], time.time())
                    if self.on_start:
                        self.on_start(self.cur)
                self._last = now
        elif ev == "stream" and self.cur is not None:
            s = self.cur
            fn = int(d.get("fn", 0)) & 0x7FFF
            pay = bytes.fromhex(d.get("payload", ""))
            trusted = bool(d.get("trusted"))
            self._place(s, fn, trusted, now)
            if s.first_fn is None or ((fn - s.first_fn) & 0x7FFF) >= s.span:
                pass                          # outside the span: counted as implausible, never stored (memory stays bounded by the span)
            elif fn in s.frames or (not trusted and fn in s.untrusted):
                s.duplicates += 1
            elif trusted:
                s.frames[fn] = pay
                s.untrusted.pop(fn, None)
                if "fec_corrected" in d:
                    s.fec_corrected.append(int(d["fec_corrected"]))
            else:
                s.untrusted[fn] = pay
            self._last = now
            self._lost_at = None
            if d.get("eos") and d.get("trusted"):
                s.eos_seen = True
                self._close("eos")
            elif self.max_s and s.span * FRAME_S >= self.max_s:
                self._close("max_length")
        elif ev == "eot" and self.cur is not None:
            self._close("eot")
        elif ev == "lost" and self.cur is not None:
            self._lost_at = now           # keep it: the next frames may continue it (late entry, same LSF)

    @staticmethod
    def _place(s: VoiceStream, fn: int, trusted: bool, now: float | None = None) -> None:
        """Move the stream's frame-number span for one frame. Only a frame whose number is plausible may move it: an untrusted
        frame (doubtful LICH, so possibly a corrupted number) may extend the span by at most ``UNTRUSTED_JUMP`` slots, a trusted
        one by at most ``TRUSTED_JUMP`` (a longer outage is a new call). Before this rule one corrupted number made
        ``frames_missing`` thousands (found by the G-3 loss-metadata study)."""
        if s.first_fn is None:
            if not trusted:
                return                        # never start a span on a frame whose number may be garbage
            s.first_fn = s.last_fn = fn
            s.t_first = now
            return
        ahead = (fn - s.last_fn) & 0x7FFF
        limit = TRUSTED_JUMP if trusted else UNTRUSTED_JUMP
        room = limit
        if now is not None and s.t_first is not None:
            # the whole span can never be longer than the signal time since the first frame (+ slack): chained corrupted numbers,
            # trusted or not, cannot add up to more than the airtime that really elapsed
            room = max(int(max(now - s.t_first, 0.0) / FRAME_S) + AIR_SLACK - s.span, 0)
            limit = min(limit, room)
        if 0 < ahead <= limit:
            s.last_fn = fn
        elif ahead:
            behind = (s.first_fn - fn) & 0x7FFF
            if 0 < behind < 64 and behind <= room and trusted and fn < s.first_fn:
                s.first_fn = fn
            s.out_of_order += 1
            if not trusted or ahead > limit:
                s.implausible = s.implausible + 1

    def poll(self, now: float | None = None) -> None:
        """Close a stream nothing has continued for gap_s (call it with signal time, or rely on the wall clock)."""
        t = now if now is not None else self._now()
        if self.cur is not None and t - self._last > self.gap_s:
            self._close("timeout" if self._lost_at is None else "lost")

    def flush(self) -> None:
        if self.cur is not None:
            self._close("flush")

    def _close(self, why: str) -> None:
        s, self.cur, self._lost_at = self.cur, None, None
        if s is None:
            return
        s.end_reason = why
        if s.span < 3:
            self.counters["fragments_dropped"] += 1
            return
        self.counters["streams"] += 1
        self.done.append(s)
        if self.on_stream:
            self.on_stream(s)


# ---- loopback ------------------------------------------------------------------------------------------------------------
def golden_codec_bits(mode: int) -> bytes | None:
    """The audio lab's stored Codec 2 bit stream for its deterministic 'demo_male' item (reference backend)."""
    try:
        v = json.loads(GOLDEN.read_text())["vectors"]
    except (OSError, ValueError, KeyError):
        return None
    e = v.get(f"ref-{mode}") or {}
    return bytes.fromhex(e["bits_hex"]) if e.get("bits_hex") else None


def loopback(codec: bytes, mode: int, *, imp: channel.Impairments | None = None, seed: int = 1,
             rate: float = 250_000.0, offset_hz: float = 50_000.0, receiver: str = "modem",
             conceal: str = "repeat_then_mute", chunking="variable") -> dict:
    """Codec 2 bits -> M17 stream -> IQ -> channel -> receiver -> assembled stream; compares bits frame by frame."""
    z, nframes = stream_iq(codec, mode, rate=rate, offset_hz=offset_hz)
    lead = np.zeros(int(0.2 * rate), np.complex64)
    z = np.concatenate([lead, z, lead])
    z = channel.apply(z, rate, imp or channel.Impairments(cnr_db=30), seed=seed, signal_power=0.09)
    asm = VoiceAssembler()
    if receiver == "modem":
        from .modem_rx import ModemReceiver
        rx = ModemReceiver(rate, offset_hz, label="SYNTHETIC", on_event=asm.event)
    else:
        from .decoder import Decoder
        rx = Decoder(rate, offset_hz, label="SYNTHETIC", on_event=asm.event)
    t0 = time.perf_counter()
    for c in channel.chunks(z, chunking, seed=seed):
        rx.feed(c)
    rx.flush()
    asm.flush()
    proc = time.perf_counter() - t0
    rx.close()
    pays = frame_payloads(codec, mode)
    res = {"mode": mode, "frames_sent": nframes, "streams": len(asm.done), "proc_s": round(proc, 3),
           "signal_s": round(len(z) / rate, 3), "label": "SYNTHETIC"}
    if not asm.done:
        return res | {"frames_ok": 0, "frames_bit_exact": 0, "codec_bytes_exact": False}
    s = max(asm.done, key=lambda x: x.span)
    exact = sum(1 for i, p in enumerate(pays) if s.frames.get(i) == p)
    wrong = sum(1 for i, p in enumerate(pays) if i in s.frames and s.frames[i] != p)
    out, fill = s.codec_bytes(conceal)
    want = b"".join(codec_of(p, mode) for p in pays)
    return res | s.stats() | {"frames_bit_exact": exact, "frames_trusted_but_wrong": wrong,
                              "codec_bytes_exact": out == want, "concealed": len([f for f in fill if f in
                                                                                  ("muted", "repeated")]),
                              "codec_out": out, "codec_in": want}


def pcm_loopback(seconds: float, mode: int, **kw) -> dict:
    """PCM -> Codec 2 -> M17 -> IQ -> receiver -> Codec 2 -> PCM. The PCM comparison is against decoding the sent
    bits directly (the codec's own loss is not the modem's): identical bits give identical PCM."""
    from m17link import voice_msg
    c2 = voice_msg.Codec2()
    if not c2.available:
        return {"skipped": c2.problem}
    pcm = voice_msg.synthetic_speech(seconds, seed=kw.pop("speech_seed", 1))
    bits = c2.encode(pcm, mode)
    r = loopback(bits, mode, **kw)
    ref = c2.decode(bits, mode)
    ref2 = c2.decode(bits, mode)
    # libcodec2's decoder is not deterministic across instances (a shared random generator for unvoiced phase):
    # the same bits decoded twice differ. The floor of the PCM comparison is therefore direct-vs-direct.
    e0 = ref.astype(np.float64) - ref2
    p0 = float(np.mean(ref.astype(np.float64) ** 2))
    r["pcm_direct_twice_snr_db"] = None if not np.any(e0) else round(float(10 * np.log10(p0 / np.mean(e0 ** 2))), 1)
    if r.get("codec_out"):
        got = c2.decode(r["codec_out"][: len(bits)].ljust(len(bits), b"\x00"), mode)
        n = min(len(ref), len(got))
        err = ref[:n].astype(np.float64) - got[:n]
        r["pcm_identical"] = bool(np.array_equal(ref[:n], got[:n]))
        p = float(np.mean(ref[:n].astype(np.float64) ** 2))
        r["pcm_snr_vs_direct_db"] = None if not np.any(err) else round(float(10 * np.log10(p / np.mean(err ** 2))), 1)
    r["pcm_seconds"] = seconds
    return {k: v for k, v in r.items() if k not in ("codec_out", "codec_in")}
