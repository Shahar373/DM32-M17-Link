# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Live M17 message decoding on complex IQ: the M17Link Core receiver plus message assembly.

Signal path (all in the C core except message parsing): complex IQ -> frequency translation to the channel ->
channel filter and decimation -> FM discriminator -> resampling to 48 kHz -> symbol recovery -> frame sync -> LSF
(Viterbi + CRC) -> packet frames -> packet reassembly -> packet CRC-16. Here: the message formats the DM32
firmware actually sends (docs/phase12/DECODER_VALIDATION.md):

  * M17 SMS packet: type 0x05, UTF-8 text, one NUL terminator, M17 packet CRC-16.
  * M17Link VD text in a RAW packet: type 0x00, then a VD message (0xD1, CRC-16 of its own).
  * M17Link VD text in the data half of a Codec 2 1600 voice+data stream (8-byte slots, trusted frames only).

The decoder state lives across IQ blocks of any size; only a real discontinuity (a gap the source reports, a retune
or a rate change) rebuilds it. Corrupted frames never become messages: a message needs a valid LSF (CRC) for its
source address, a valid packet CRC (or, for VD, the VD CRC) and strictly valid UTF-8.
"""
from __future__ import annotations

import dataclasses
import hashlib
import time
import uuid

import numpy as np

from m17link import core, vdata  # noqa: E402
from m17link import location as m17loc  # noqa: E402
from m17link.telemetry import rc23rx  # noqa: E402

CS = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/."
BROADCAST = 0xFFFFFFFFFFFF
CHANNEL_BW_HZ = 12_500.0           # the level meter's band around the channel (M17 occupies ~9 kHz)
DUP_WINDOW_S = 0.25               # a packet takes >= 0.12 s on air: two equal packet events closer than this
#                                   are the same transmission reported twice, never two transmissions


def callsign(v: int) -> str:
    if v == BROADCAST:
        return "@ALL"
    if v == 0 or v >= 40 ** 9:
        return f"#{v:012X}"
    s = ""
    while v:
        v, r = divmod(v, 40)
        s += CS[r]
    return s


def lsf_fields(lsf: bytes) -> dict:
    t = int.from_bytes(lsf[12:14], "big")
    return {"dst_raw": int.from_bytes(lsf[0:6], "big"), "src_raw": int.from_bytes(lsf[6:12], "big"),
            "dst": callsign(int.from_bytes(lsf[0:6], "big")), "src": callsign(int.from_bytes(lsf[6:12], "big")),
            "type": t, "stream": bool(t & 1), "data_type": (t >> 1) & 3, "encryption": (t >> 3) & 3,
            "enc_subtype": (t >> 5) & 3, "can": (t >> 7) & 0xF, "signed": bool(t & 0x0800), "meta": lsf[14:28]}


def strict_utf8(b: bytes) -> str | None:
    try:
        s = b.decode("utf-8", "strict")
    except UnicodeDecodeError:
        return None
    if any(ord(ch) < 0x20 and ch not in "\t\n" for ch in s):
        return None
    return s


@dataclasses.dataclass
class Message:
    """One decoded, validated M17 text message from one transmission."""
    id: str
    kind: str                 # "sms" | "vd_packet" | "vd_stream"
    src: str
    dst: str
    can: int
    text: str
    payload_hex: str
    label: str                # LIVE | SYNTHETIC | REPLAY
    t_wall: float             # when the decoder finished it (time.time())
    block_wall: float         # when the IQ block that completed it arrived
    sample: int               # 48 kHz sample index in the decoder's stream (with its generation)
    level_dbfs: float | None  # in-channel level of the block, uncalibrated dBFS
    above_floor_db: float | None
    vd_id: int | None = None
    vd_ack_requested: bool = False
    crc: str = "valid"
    frequency_hz: float | None = None
    # reliable-messaging interface (contract v1.4): the message's own wire facts, passed on unchanged
    vd_crc: int | None = None         # the VD message's own CRC-16 (the duplicate key of PR #40 section 4)
    vd_dst: str | None = None         # the VD DST field (who the message is for) when the sender set DST, else None
    vd_repeat: bool = False           # heard before (same source, id, type and CRC); only set when vd_repeats="report"

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class AckReport:
    """A standalone VD ACK (type 6) heard on the air: ``acked_id`` and ``result`` exactly as the sender put them.

    Nothing here decides anything. The SDR layer does not match an ACK to a message, does not time one out and never
    repeats a transmission: the retry owner is the Gateway (or the radio's firmware), see
    ``sdr/docs/RELIABLE_MESSAGING_INTERFACE.md``. ``duplicate`` only says that the same (source, acked_id, result, CRC)
    was heard before in this decoder's memory; the ACK is still delivered, whatever its age (a late ACK is valid)."""
    id: str
    kind: str                 # "vd_packet" | "vd_stream"
    src: str                  # LSF source: who acknowledges
    dst: str                  # LSF destination
    vd_dst: str | None        # the VD DST field (the station being acknowledged), None when not set
    wire_id: int              # the ACK message's own VD id
    acked_id: int             # the id of the message it acknowledges
    result: int               # 0 ok, 1 duplicate, 2 rejected (other values are kept as received)
    crc: int                  # the ACK message's own CRC-16
    label: str
    t_wall: float
    sample: int
    duplicate: bool = False
    level_dbfs: float | None = None
    frequency_hz: float | None = None

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class Rc23Raw:
    """RC2.3 C3: one raw VD packet (v1 / D1 / DT1 header) with what the receiver knows of it. Not validated here.
    ``dst`` is the LSF destination (``@ALL`` for broadcast). ``level_dbfs`` is the channel level of this
    transmission (relative to full scale, NOT a calibrated dBm RSSI)."""
    src: str
    dst: str
    raw: bytes
    t_wall: float
    frequency_hz: float | None = None
    level_dbfs: float | None = None
    packet_type: int = 0


@dataclasses.dataclass
class LocationReport:
    """One location a radio sent (VD location in a packet or a 1600 stream, or LSF META GNSS). Phase 16.

    ``location`` holds the decoded fields (``m17link.location`` decode_vd_location / decode_meta_gnss). Nothing is
    added that the radio did not send: no fix time for v1 and META GNSS, never a position from the signal level."""
    id: str
    kind: str                 # "vd_packet" | "vd_stream" | "meta_gnss"
    src: str
    protocol: str             # m17-vd-location-v1 | m17-vd-location-v2 | m17-meta-gnss
    location: dict
    label: str
    t_wall: float
    frequency_hz: float | None = None
    level_dbfs: float | None = None
    vd_id: int | None = None

    def to_event(self, source: str, receiver_id: str | None = None, channel: str | None = None) -> dict:
        """As an ``m17link.location.v1`` event for the Station Map."""
        sim = self.label != "LIVE"
        if self.kind == "meta_gnss":
            return m17loc.meta_gnss_event(self.location, callsign=self.src, source=source,
                                          received_time=self.t_wall, receiver_id=receiver_id, channel=channel,
                                          frequency_hz=self.frequency_hz, simulation=sim)
        return m17loc.vd_location_event(self.location, callsign=self.src, source=source, received_time=self.t_wall,
                                        receiver_id=receiver_id, channel=channel, frequency_hz=self.frequency_hz,
                                        message_id=self.vd_id, simulation=sim)


class Stages:
    """Where the signal path stops: one counter per stage, in order."""
    NAMES = ["iq_blocks", "iq_samples", "rf_detected", "m17_sync", "lsf_valid", "lsf_fail", "packet_received",
             "crc_valid", "crc_fail", "stream_frames", "stream_untrusted", "message_decoded", "message_rejected",
             "unsupported", "duplicates", "discontinuities", "decoder_rebuilds",
             # Phase 12.3: validated counts beside the candidate counts above (docs/phase12/SDR_DECODER_AUDIT.md).
             # m17_sync, packet_received and stream_frames are CANDIDATES: a lock, a packet or a frame the demodulator
             # assembled, noise included. The validated ones passed every check that applies to them
             "packet_validated", "packet_no_session_lsf", "stream_trusted", "stream_voice_data", "lsf_expired",
             "nonfinite_samples",
             # Phase 16: location reports decoded (never forwarded to Telegram)
             "location_decoded", "ack_decoded", "ack_duplicate", "vd_repeat_reported"]

    # what each counter means, for the session summary and the Studio monitor
    CANDIDATE = ("m17_sync", "packet_received", "stream_frames")
    VALIDATED = ("lsf_valid", "crc_valid", "packet_validated", "stream_trusted", "stream_voice_data", "message_decoded")

    def __init__(self):
        self.c = {k: 0 for k in self.NAMES}
        self.reject_reasons: dict[str, int] = {}

    def inc(self, k: str, n: int = 1) -> None:
        self.c[k] = self.c.get(k, 0) + n

    def summary(self) -> dict:
        """Candidates beside what was validated, with the reasons nothing became a message. A candidate is not a
        lost message: a sync lock, a packet with a failed CRC or a stream frame can come from noise."""
        c = self.c
        return {
            "candidates": {"sync_locks": c["m17_sync"], "packets": c["packet_received"],
                           "stream_frames": c["stream_frames"]},
            "validated": {"lsf": c["lsf_valid"], "packets_crc_ok": c["crc_valid"],
                          "packets_with_session_lsf": c["packet_validated"],
                          "stream_frames_trusted": c["stream_trusted"],
                          "stream_frames_1600_voice_data": c["stream_voice_data"],
                          "messages": c["message_decoded"]},
            "rejected": {"lsf_crc_fail": c["lsf_fail"], "packet_crc_fail": c["crc_fail"],
                         "packet_without_session_lsf": c["packet_no_session_lsf"],
                         "messages": c["message_rejected"], "duplicates": c["duplicates"],
                         "reasons": dict(self.reject_reasons)},
            "note": "Candidates include noise: a failed CRC is not evidence of a lost message.",
        }

    def reject(self, why: str) -> None:
        self.c["message_rejected"] += 1
        self.reject_reasons[why] = self.reject_reasons.get(why, 0) + 1


class ChannelLevel:
    """In-channel level, uncalibrated dBFS (a full-scale complex tone is 0 dBFS), measured on every nfft-sample
    segment of the IQ, and kept for a few seconds so a message can report the level during its own transmission.
    above_floor_db compares the channel with the median bin power across the whole IQ band: a relative
    indicator, not an SNR."""

    def __init__(self, rate: float, offset_hz: float, bw_hz: float = CHANNEL_BW_HZ, nfft: int = 4096,
                 keep_s: float = 5.0):
        self.rate, self.offset, self.bw, self.nfft = rate, offset_hz, bw_hz, nfft
        f = np.fft.fftfreq(nfft, 1.0 / rate)
        self.in_band = np.abs(f - offset_hz) <= bw_hz / 2
        self.nband = max(1, int(np.sum(self.in_band)))
        self.win = np.hanning(nfft).astype(np.float32)
        self.wpow = float(np.sum(self.win ** 2))
        self.hist: list[tuple[int, float, float]] = []      # (end sample, band power, floor power)
        self.keep = int(keep_s * rate)
        self.pos = 0
        self._tail = np.zeros(0, np.complex64)
        self.last_dbfs: float | None = None
        self.last_above: float | None = None

    def measure(self, z: np.ndarray) -> tuple[float | None, float | None]:
        """Measure every whole segment of z (carrying a partial one over); returns the block's peak."""
        n = self.nfft
        z = np.concatenate([self._tail, z]) if len(self._tail) else z
        k = len(z) // n
        self._tail = z[k * n:].copy()
        if k == 0:
            return self.last_dbfs, self.last_above
        segs = z[:k * n].reshape(k, n) * self.win
        p = np.abs(np.fft.fft(segs, axis=1)) ** 2 / (self.wpow * n)
        band = p[:, self.in_band].sum(axis=1)
        floor = np.median(p, axis=1) * self.nband
        for i in range(k):
            self.pos += n
            self.hist.append((self.pos, float(band[i]), float(floor[i])))
        cut = self.pos - self.keep
        while self.hist and self.hist[0][0] < cut:
            self.hist.pop(0)
        i = int(np.argmax(band))
        self.last_dbfs = _db(band[i])
        self.last_above = _db(band[i] / (floor[i] + 1e-20))
        return self.last_dbfs, self.last_above

    def peak(self, start: int, end: int) -> tuple[float | None, float | None]:
        """Peak in-channel level over input samples [start, end] (the transmission), and its height above the
        floor (the lower quartile of the kept history's floor estimates)."""
        if not self.hist:
            return None, None
        lo, hi = start - self.nfft, end + self.nfft
        seg = [h for h in self.hist if lo <= h[0] <= hi] or self.hist[-1:]
        b = max(seg, key=lambda h: h[1])
        floors = sorted(h[2] for h in self.hist)
        return _db(b[1]), _db(b[1] / (floors[len(floors) // 4] + 1e-20))


def _db(x: float) -> float:
    return round(float(10 * np.log10(x + 1e-20)), 1)


class Decoder:
    """Feed complex64 IQ blocks; get Message objects through on_message and stage counters in .stages."""

    def __init__(self, rate: float, tune_offset_hz: float, *, label: str = "LIVE", invert: bool = False,
                 frequency_hz: float | None = None, rf_detect_db: float = 10.0, on_message=None, on_event=None,
                 on_location=None, decode_location: bool = True, location_format_b: bool = False,
                 channel_bw_hz: float = 0.0, measure_level: bool = True, on_ack=None, vd_repeats: str = "suppress",
                 on_rc23=None):
        if vd_repeats not in ("suppress", "report"):
            raise ValueError("vd_repeats must be 'suppress' or 'report'")
        if rate < 48_000:
            raise ValueError(f"sample rate {rate:.0f} S/s is below the 48000 S/s minimum")
        if abs(tune_offset_hz) > rate / 2 - 7_000:
            raise ValueError(f"the channel is {tune_offset_hz:+.0f} Hz from the centre: outside the "
                             f"{rate:.0f} S/s band (keep it within +/-{rate / 2 - 7000:.0f} Hz)")
        self.rate, self.offset, self.label, self.invert = rate, tune_offset_hz, label, invert
        self.channel_bw_hz = channel_bw_hz     # 0: the C core's default (8000 Hz one-sided cutoff)
        self.measure_level = measure_level     # False: the caller measures levels (modem_rx.ModemReceiver)
        self.frequency_hz = frequency_hz
        self.rf_detect_db = rf_detect_db
        self.on_message, self.on_event = on_message, on_event
        self.on_location = on_location
        self.on_ack = on_ack                 # called with an AckReport for each standalone VD ACK (type 6)
        # RC2.3 C3 (opt-in; None keeps the behaviour before C3): every VD packet whose header announces Legacy Location
        # v1, Directed Location D1 or Directed Device Telemetry DT1 is handed over RAW with its LSF source AND
        # destination (an Rc23Raw), unvalidated; the receiver (gateway rc23.py) validates it. Without this hook D1
        # and DT1 are rejected here (VD type 9 / 12-byte location body) and v1 loses its LSF destination.
        self.on_rc23 = on_rc23
        # "suppress" (default, the behaviour before contract v1.4): a VD text heard again within vdata.DEDUP_MS is dropped.
        # "report": it is delivered again with vd_repeat=True so the Gateway can acknowledge it again (a lost ACK
        # makes the sender repeat; PR #40 section 4: the receiver shows it once but acknowledges every copy).
        self.vd_repeats = vd_repeats
        self._ack_seen: dict[tuple, float] = {}
        self._vd_rep: dict[tuple, tuple] = {}          # report mode: (src, id, type, crc) -> (time, transmission serial)
        self._tx_serial = 0
        self.decode_location, self.location_format_b = decode_location, location_format_b
        self._meta_seen: dict[tuple, float] = {}       # (src, META bytes) -> time: one report per transmission
        self.stages = Stages()
        self.level = ChannelLevel(rate, tune_offset_hz)
        self.gen = 0
        self._rf_on = False
        self._recent: list[tuple[str, int]] = []    # (content key, sample) of recent packet messages
        self._vd_seen: dict[tuple, float] = {}         # (src, VD id, type) -> time: a VD message sent again
        self.last_message: Message | None = None
        self._rx = None
        self._build()

    # ---- receiver lifecycle -----------------------------------------------------------------------------------
    def _build(self):
        if self._rx is not None:
            self._rx.close()
            self.stages.inc("decoder_rebuilds")
            self.gen += 1
        self._tx: dict | None = None       # the current transmission: LSF fields
        self._slots = vdata.SlotReceiver(loc_v2=self.location_format_b)
        self._block_wall = time.time()
        self._rx = core.IqReceiver(self.rate, tune_offset_hz=self.offset, channel_bw_hz=self.channel_bw_hz,
                                   invert=self.invert, on_event=self._event, keep_events=False)

    def discontinuity(self, why: str = "gap") -> None:
        """The source lost samples or retuned: drop partial frames (never stitch across a gap)."""
        self.stages.inc("discontinuities")
        self._build()

    def retune(self, rate: float, tune_offset_hz: float, frequency_hz: float | None = None) -> None:
        self.rate, self.offset = rate, tune_offset_hz
        if frequency_hz is not None:
            self.frequency_hz = frequency_hz
        self.level = ChannelLevel(rate, tune_offset_hz)
        self.discontinuity("retune")

    def close(self):
        if self._rx is not None:
            self._rx.flush()
            self._rx.close()
            self._rx = None

    def counters(self) -> dict:
        return self._rx.counters() if self._rx else {}

    # ---- input ------------------------------------------------------------------------------------------------
    def feed(self, z: np.ndarray, block_wall: float | None = None) -> None:
        """z: complex64 IQ at self.rate, full scale |z| = 1."""
        z = np.ascontiguousarray(z, dtype=np.complex64)
        if len(z) and not np.isfinite(z.view(np.float32)).all():
            # a broken source block (NaN or Inf): zeroed and counted, so neither the demodulator nor the level meter
            # is poisoned (Phase 12.4 receiver recovery)
            bad = ~np.isfinite(z.real) | ~np.isfinite(z.imag)
            self.stages.inc("nonfinite_samples", int(bad.sum()))
            z = np.where(bad, np.complex64(0), z).astype(np.complex64)
        self._block_wall = block_wall if block_wall is not None else time.time()
        self.stages.inc("iq_blocks")
        self.stages.inc("iq_samples", len(z))
        if self.measure_level:
            _, above = self.level.measure(z)
            on = above is not None and above >= self.rf_detect_db
        else:
            on = False
        if on and not self._rf_on:
            self.stages.inc("rf_detected")
        self._rf_on = on
        self._rx.feed(z)

    def flush(self):
        if self._rx:
            self._rx.flush()

    # ---- events from the C receiver -----------------------------------------------------------------------------
    def _event(self, d: dict, _raw) -> None:
        ev = d.get("event")
        if self.on_event:
            self.on_event(d)
        if ev == "sync":
            self.stages.inc("m17_sync")
        elif ev == "lsf":
            if d.get("crc_ok"):
                self.stages.inc("lsf_valid")
                self._tx = lsf_fields(bytes.fromhex(d["lsf"])) | {"lsf_hex": d["lsf"], "sample": d.get("sample", 0)}
                self._tx_serial += 1          # one LSF = one transmission (a retry has the identical LSF bytes)
                self._meta_gnss(self._tx)
            else:
                self.stages.inc("lsf_fail")
        elif ev == "packet":
            self.stages.inc("packet_received")
            if "lsf_crc_ok" in d:
                # the packet's own session LSF (core.event_to_dict): an LSF from an earlier transmission can never
                # name this packet's source
                own = d.get("lsf") if d.get("lsf_crc_ok") else None
                prev = self._tx if self._tx is not None and self._tx.get("lsf_hex") == own else None
                self._tx = (lsf_fields(bytes.fromhex(own)) | {"lsf_hex": own,
                            "sample": prev["sample"] if prev else d.get("sample", 0)} if own else None)
                if own and prev is None:
                    self._tx_serial += 1
            if d.get("crc_ok"):
                self.stages.inc("crc_valid")
                self._packet(bytes.fromhex(d["data"]), d.get("sample", 0))
            else:
                self.stages.inc("crc_fail")
        elif ev == "stream":
            self.stages.inc("stream_frames")
            self._stream(d)
        elif ev in ("eot", "lost"):
            if self._slots.active:
                self._slots.end()
            if self._tx is not None:
                self.stages.inc("lsf_expired")      # the transmission ended: its LSF names nothing after this
            self._tx = None

    def _accept(self, kind, text, payload, sample, vd=None) -> None:
        t = self._tx
        key = hashlib.sha256(f"{kind}|{t['src_raw']}|{t['dst_raw']}|".encode() + payload).hexdigest()
        gs = self.gen * (1 << 48) + int(sample)
        win = int(DUP_WINDOW_S * 48000)
        self._recent = [(k, s) for k, s in self._recent if abs(gs - s) < 48000 * 10]
        if any(k == key and abs(gs - s) < win for k, s in self._recent):
            self.stages.inc("duplicates")
            return
        self._recent.append((key, gs))
        vd_repeat = False
        vcrc = int.from_bytes(payload[-2:], "big") if vd is not None else None   # the VD CRC-16 as sent
        if vd is not None:
            # the same VD message (same sender and message number) heard again, e.g. the 1600 route's second copy
            # or a resend: one notification (vdata.DEDUP_MS, as the firmware's own receiver)
            now = time.time()
            self._vd_seen = {k: v for k, v in self._vd_seen.items() if now - v < vdata.DEDUP_MS / 1000}
            self._vd_rep = {k: v for k, v in self._vd_rep.items() if now - v[0] < vdata.DEDUP_MS / 1000}
            if self.vd_repeats == "report":
                # contract v1.4: key = source, id, type AND the message's own CRC (PR #40 section 4). A copy heard in
                # the SAME transmission (the 1600 route repeats a message) is still dropped; a copy in a LATER one is
                # delivered, flagged vd_repeat, so the Gateway can acknowledge it again. A restarted sender that reuses
                # an id for a different text has another CRC and is a new message.
                vk = (t["src_raw"], vd.id, vd.type, vcrc)
                prev = self._vd_rep.get(vk)
                if prev is not None and prev[1] == self._tx_serial:
                    self._vd_rep[vk] = (now, self._tx_serial)
                    self.stages.inc("duplicates")
                    return
                vd_repeat = prev is not None
                self._vd_rep[vk] = (now, self._tx_serial)
                if vd_repeat:
                    self.stages.inc("vd_repeat_reported")
            else:
                vk = (t["src_raw"], vd.id, vd.type)
                if vk in self._vd_seen:
                    self._vd_seen[vk] = now
                    self.stages.inc("duplicates")
                    return
                self._vd_seen[vk] = now
        start = t.get("sample", sample)
        dur48 = max(0, int(sample) - int(start)) + int(0.1 * 48000)
        # the C receiver counts 48 kS/s samples since this decoder generation began, as does the level meter's
        # input-sample position (both restart on a rebuild); the end is the packet event, the start its LSF
        k = self.rate / 48000
        dbfs, above = self.level.peak(int((int(sample) - dur48) * k), int(int(sample) * k))
        m = Message(id=uuid.uuid4().hex[:12], kind=kind, src=t["src"], dst=t["dst"], can=t["can"], text=text,
                    payload_hex=payload.hex(), label=self.label, t_wall=time.time(), block_wall=self._block_wall,
                    sample=gs, level_dbfs=dbfs, above_floor_db=above, frequency_hz=self.frequency_hz,
                    vd_id=vd.id if vd else None, vd_ack_requested=bool(vd and vd.flags & vdata.F_ACKREQ),
                    vd_crc=vcrc,
                    vd_dst=callsign(vd.dst) if vd is not None and vd.flags & vdata.F_DST else None,
                    vd_repeat=vd_repeat)
        self.stages.inc("message_decoded")
        self.last_message = m
        if self.on_message:
            self.on_message(m)

    def _ack(self, m, kind: str, sample: int, raw: bytes) -> None:
        """A standalone VD ACK: validated by vdata.decode (magic, CRC, body), passed on with every field unchanged."""
        t = self._tx
        if len(m.body) != 3:
            self.stages.reject("VD ack: bad body")
            return
        acked, result = m.as_ack()
        crc = int.from_bytes(raw[-2:], "big")        # the CRC as sent (decode() verified it)
        now = time.time()
        self._ack_seen = {k: v for k, v in self._ack_seen.items() if now - v < vdata.DEDUP_MS / 1000}
        key = (t["src_raw"], acked, result, crc, m.dst)
        dup = key in self._ack_seen
        self._ack_seen[key] = now
        self.stages.inc("ack_decoded")
        if dup:
            self.stages.inc("ack_duplicate")
        if self.on_ack:
            self.on_ack(AckReport(
                id=uuid.uuid4().hex[:12], kind=kind, src=t["src"], dst=t["dst"],
                vd_dst=callsign(m.dst) if m.flags & vdata.F_DST else None, wire_id=m.id, acked_id=acked, result=result,
                crc=crc, label=self.label, t_wall=now, sample=self.gen * (1 << 48) + int(sample), duplicate=dup,
                level_dbfs=self.level.last_dbfs, frequency_hz=self.frequency_hz))

    def _vd_repeat(self, vd) -> bool:
        """The same VD message (sender, message number, type) heard again within vdata.DEDUP_MS."""
        now = time.time()
        self._vd_seen = {k: v for k, v in self._vd_seen.items() if now - v < vdata.DEDUP_MS / 1000}
        vk = (self._tx["src_raw"], vd.id, vd.type)
        seen = vk in self._vd_seen
        self._vd_seen[vk] = now
        return seen

    def _emit_location(self, kind: str, protocol: str, loc: dict, vd_id: int | None) -> None:
        r = LocationReport(id=uuid.uuid4().hex[:12], kind=kind, src=self._tx["src"], protocol=protocol, location=loc,
                           label=self.label, t_wall=time.time(), frequency_hz=self.frequency_hz,
                           level_dbfs=self.level.last_dbfs, vd_id=vd_id)
        self.stages.inc("location_decoded")
        if self.on_location:
            self.on_location(r)

    def _location(self, m, kind: str) -> None:
        """A VD location (Phase 16): validated, de-duplicated like a text, then reported. Never a Message: a location
        is not forwarded to Telegram."""
        if self._tx is None:
            return
        try:
            loc = m17loc.decode_vd_location(m.body, accept_v2=self.location_format_b)
        except m17loc.LocationError as e:
            self.stages.reject(f"VD location: {e}")
            return
        if self._vd_repeat(m):
            self.stages.inc("duplicates")
            return
        self._emit_location(kind, f"m17-vd-location-v{loc['version']}", loc, m.id)

    def _meta_gnss(self, t: dict) -> None:
        """LSF META of type GNSS (no encryption, subtype 1): one report per transmission and sender."""
        if not self.decode_location or t["encryption"] != 0 or t["enc_subtype"] != 1:
            return
        meta = bytes(t["meta"])
        if len(meta) != 14 or not any(meta):
            return
        now = time.time()
        self._meta_seen = {k: v for k, v in self._meta_seen.items() if now - v < 30}
        key = (t["src_raw"], meta)
        if key in self._meta_seen:
            return
        self._meta_seen[key] = now
        g = m17loc.decode_meta_gnss(meta)
        if not g["validity"] & 8:
            # no position in it: counted, never shown as a position
            self.stages.reject("META GNSS without a valid position")
            return
        self._emit_location("meta_gnss", "m17-meta-gnss", g, None)

    def _packet(self, body: bytes, sample: int) -> None:
        t = self._tx
        if t is None:
            self.stages.inc("packet_no_session_lsf")
            self.stages.reject("packet without a valid LSF (source unknown)")
            return
        self.stages.inc("packet_validated")
        if t["stream"]:
            self.stages.reject("packet data under a stream LSF")
            return
        if t["encryption"]:
            self.stages.reject("encrypted (never decrypted, never forwarded)")
            return
        if not body:
            self.stages.reject("empty packet")
            return
        if body[0] == 0x05:
            if len(body) < 2 or body[-1] != 0 or 0 in body[1:-1]:
                self.stages.reject("SMS without exactly one NUL terminator")
                return
            text = strict_utf8(body[1:-1])
            if text is None or not text:
                self.stages.reject("SMS text is not valid UTF-8")
                return
            self._accept("sms", text, body, sample)
        elif body[0] == 0x00 and len(body) > 1 and body[1] == vdata.MAGIC:
            raw = body[1:]
            if self.on_rc23 is not None and rc23rx.kind_of(raw):
                t = self._tx
                self.stages.inc("rc23_raw")
                self.on_rc23(Rc23Raw(src=t["src"], dst=t["dst"], raw=bytes(raw), t_wall=time.time(),
                                     frequency_hz=self.frequency_hz, level_dbfs=self.level.last_dbfs,
                                     packet_type=0))
                return
            try:
                m = vdata.decode(raw, self.location_format_b)
            except vdata.VDError as e:
                self.stages.reject(f"VD packet: {e}")
                return
            if vdata.peek_len(raw) != len(raw):
                self.stages.reject("VD packet: trailing bytes")
                return
            if m.type == vdata.LOCATION and self.decode_location:
                self._location(m, "vd_packet")
                return
            if m.type == vdata.ACK:
                self._ack(m, "vd_packet", sample, raw)
                return
            if m.type != vdata.TEXT:
                self.stages.inc("unsupported")
                self.stages.reject(f"VD type {m.type} is not text")
                return
            text = strict_utf8(m.body)
            if text is None:
                self.stages.reject("VD text is not valid UTF-8")
                return
            self._accept("vd_packet", text, body, sample, m)
        else:
            self.stages.inc("unsupported")
            self.stages.reject(f"packet type 0x{body[0]:02x} is not a text message")

    def _stream(self, d: dict) -> None:
        t = self._tx
        if t is None or not t["stream"] or t["data_type"] != 3 or t["encryption"]:
            return              # only Codec 2 1600 voice+data streams carry VD slots
        if d.get("trusted"):
            self.stages.inc("stream_trusted")
        if not d.get("trusted"):
            self.stages.inc("stream_untrusted")
            self._slots.push(t["src_raw"], bytes(8), int(time.time() * 1000), lost=True)
            return
        self.stages.inc("stream_voice_data")
        slot = bytes.fromhex(d["payload"])[8:16]
        m, dup = self._slots.push(t["src_raw"], slot, int(time.time() * 1000))
        if m is None:
            return
        if dup:
            self.stages.inc("duplicates")
            return
        if m.type == vdata.LOCATION and self.decode_location:
            self._location(m, "vd_stream")
            return
        if m.type == vdata.ACK:
            self._ack(m, "vd_stream", d.get("sample", 0), m.encode())
            return
        if m.type != vdata.TEXT:
            self.stages.inc("unsupported")
            return
        text = strict_utf8(m.body)
        if text is None:
            self.stages.reject("VD text is not valid UTF-8")
            return
        self._accept("vd_stream", text, m.encode(), d.get("sample", 0), m)
