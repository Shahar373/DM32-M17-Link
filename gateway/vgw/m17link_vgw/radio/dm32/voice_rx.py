# SPDX-License-Identifier: MIT
"""Path A, host side: the DM32's forwarded M17 voice stream (KISS port 2) -> one ``RxFrame("voice")`` for the Gateway voice
engine (docs/post-rc1/DM32_DIRECT_VOICE.md).

Input is what the SDK client already parses: ``RxLsf`` (stream LSF), ``RxStream`` (26-byte stream frame: frame number, EOS bit,
16-byte payload) and ``RxLoss`` (0-byte frame: signal lost before EOS). Nothing here writes to the radio, so it cannot touch
the line discipline. Pure logic with an injectable clock: no serial port, no thread of its own.

Reused, not re-implemented: ``m17link_sdr.voice.VoiceStream`` (frames placed by frame number, loss and concealment maths, the
same ``stats()`` the SDR path hands to ``VoiceService._with_rx_loss``) and the SDR's public span-jump limits (``TRUSTED_JUMP``, ``UNTRUSTED_JUMP``).
The state machine around them is new because a KISS stream has no sample clock and the firmware has already filtered
untrusted frames: only the *host link* can corrupt a frame (CRC), and that frame is kept apart as ``untrusted``.

Rules:
* a stream is ``header -> frames -> end``; the end is the EOS bit (``eos_seen``), a 0-byte loss frame, ``idle_close_s`` without
  a frame, a new LSF, the cable going away (``abort``) or the length bound. Every end except EOS leaves ``tail_unknown`` true:
  frames lost at the end cannot be counted, and the report says so instead of guessing;
* frames are placed by number: a missing frame keeps its 40 ms slot (repeat once, then mute), a duplicate is counted once,
  a late frame is placed (``out_of_order``); frames with no LSF, malformed frames and frames beyond the bound are counted and
  never stored. Memory is therefore bounded by ``max_s`` (125 s = 3125 frames x 16 B = 50 kB);
* a stream is delivered at most once (it is closed once), and ``raw_id`` is unique per stream and per boot, so the voice
  service's own dedup cannot swallow a different call or deliver one twice.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable

from .. import base as B

FRAME_S = 0.04


def _sdr():
    """``(VoiceStream, lsf_fields, TRUSTED_JUMP, UNTRUSTED_JUMP)`` or raises ImportError (the SDR package is optional)."""
    from m17link_sdr.decoder import lsf_fields
    from m17link_sdr.voice import TRUSTED_JUMP, UNTRUSTED_JUMP, VoiceStream
    return VoiceStream, lsf_fields, TRUSTED_JUMP, UNTRUSTED_JUMP


def place(s, fn: int, trusted: bool, trusted_jump: int, untrusted_jump: int) -> None:
    """Move the span of ``s`` for one frame number (same rules as the SDR assembler, without its air-time cap): an untrusted frame may extend
    the span by at most ``untrusted_jump`` slots, a trusted one by ``trusted_jump``; a frame that cannot be placed counts as implausible."""
    if s.first_fn is None:
        if trusted:                                   # never start a span on a frame whose number may be garbage
            s.first_fn = s.last_fn = fn
        return
    ahead = (fn - s.last_fn) & 0x7FFF
    limit = trusted_jump if trusted else untrusted_jump
    if 0 < ahead <= limit:
        s.last_fn = fn
    elif ahead:
        behind = (s.first_fn - fn) & 0x7FFF
        if 0 < behind < 64 and trusted and fn < s.first_fn:
            s.first_fn = fn
        s.out_of_order += 1
        if not trusted or ahead > limit:
            s.implausible += 1


class Dm32VoiceRx:
    def __init__(self, deliver: Callable[[B.RxFrame], None], *, idle_close_s: float = 1.0, max_s: float = 125.0,
                 conceal: str = "repeat_then_mute", clock: Callable[[], float] = time.monotonic,
                 wall: Callable[[], float] = time.time, simulated: bool = False):
        self.deliver, self.idle_close_s, self.conceal = deliver, idle_close_s, conceal
        self.max_frames = int(max_s / FRAME_S)
        self.clock, self.wall, self.simulated = clock, wall, simulated
        self.live = lambda kind, **k: None    # each unit while it is received (core/live.py)
        self._live_fn = None
        self.unavailable = ""
        try:
            self._VS, self._lsf_fields, self._tj, self._uj = _sdr()
        except Exception as e:  # noqa: BLE001
            self._VS = self._lsf_fields = None
            self.unavailable = f"m17link_sdr is not importable ({type(e).__name__}: {e})"
        self._lock = threading.Lock()
        self._boot = int(self.wall() * 1000)
        self._seq = 0
        self.cur = None                       # the open VoiceStream
        self._last = 0.0                      # monotonic time of the last frame of the open stream
        self._id = b""                        # who, whom and type of the open (or skipped) stream
        self._again: bytes | None = None      # the same LSF came once more within it
        self._newest: int | None = None       # its last frame number
        self._skip = False                    # the open stream passed the length bound: ignore the rest of it
        self.session_hold: bool | None = None  # capability SESSION_HOLD (bit 11); None = not read. Set by the backend
        self.session_s = 30.0                  # the radio's host-silence limit
        self.last: dict | None = None         # summary of the last stream delivered (health / UI)
        self.counters = {"streams": 0, "delivered": 0, "fragments_dropped": 0, "frames": 0, "frames_without_lsf": 0,
                         "frames_bad_crc": 0, "frames_beyond_bound": 0, "non_voice_ignored": 0, "clamped": 0,
                         "ended_eos": 0, "ended_loss": 0, "ended_idle": 0, "ended_new_lsf": 0, "ended_abort": 0,
                         "ended_bound": 0, "deliver_errors": 0}

    @property
    def available(self) -> bool:
        return not self.unavailable

    # ---- input -------------------------------------------------------------------------------------------------
    def feed(self, ev) -> None:
        if not self.available:
            return
        from m17link.client import RxLoss, RxLsf, RxStream
        with self._lock:
            if isinstance(ev, RxLsf):
                self._lsf(ev.lsf)
            elif isinstance(ev, RxStream):
                self._frame(ev.frame)
            elif isinstance(ev, RxLoss):
                self._end("loss", "ended_loss")

    def poll(self, now: float | None = None) -> None:
        """Close an open stream nothing has continued for ``idle_close_s`` (a faded call can end with no EOS and no loss frame)."""
        with self._lock:
            t = self.clock() if now is None else now
            if (self.cur is not None or self._skip) and t - self._last >= self.idle_close_s:
                self._end("idle", "ended_idle")

    def abort(self, why: str = "disconnect") -> None:
        """The cable went away or the session ended: keep what was heard, marked incomplete."""
        with self._lock:
            self._end(why, "ended_abort")

    def open(self) -> bool:
        return self.cur is not None

    # ---- state machine (lock held) -------------------------------------------------------------------------------
    def _lsf(self, lsf: bytes) -> None:
        # The radio repeats the LSF within a stream (at each full LICH cycle, six frames); its META part may change. The next frame's number tells whether
        # the stream goes on (INT-02).
        if (self.cur is not None or self._skip) and lsf[:14] == self._id:
            self._again, self._last = lsf, self.clock()
            return
        self._begin(lsf)

    def _begin(self, lsf: bytes) -> None:
        self._end("new_lsf", "ended_new_lsf")
        self._id = lsf[:14]
        f = self._lsf_fields(lsf)
        if not f["stream"] or f["data_type"] not in (2, 3) or f["encryption"] != 0:
            self.counters["non_voice_ignored"] += 1       # data-only, packet or encrypted: not voice for Telegram
            return
        self.cur = self._VS(f["src"], f["dst"], 3200 if f["data_type"] == 2 else 1600, f["can"], self.wall())
        self._last = self.clock()
        self._skip = False
        self._live_fn = None
        self.live("start", src=f["src"], dst=f["dst"], codec=f"codec2_{self.cur.mode}", simulated=self.simulated)

    def _live_unit(self, s, fn: int, payload: bytes) -> None:
        ahead = 1 if self._live_fn is None else (fn - self._live_fn) & 0x7FFF
        if 1 <= ahead <= self._tj:
            for _ in range(min(ahead - 1, 5)):
                self.live("frame", data=None)
            self._live_fn = fn
            self.live("frame", data=payload[:16 if s.mode == 3200 else 8])

    def _frame(self, sf) -> None:
        again, self._again = self._again, None
        if again is not None and (sf.crc_ok or not sf.crc_present):
            newest = self._newest
            if newest is not None and (sf.fn - newest) & 0x7FFF > 0x4000:      # it counts from the start again: the end of the first one was lost
                self._begin(again)
        if sf.crc_ok or not sf.crc_present:
            self._newest = sf.fn & 0x7FFF
        if self.cur is None:
            if self._skip:                                # the rest of a stream already closed at the length bound
                self.counters["frames_beyond_bound"] += 1
                self._last = self.clock()
                if sf.eos:
                    self._skip = False
            else:
                self.counters["frames_without_lsf"] += 1  # the LSF was not heard: no late entry on the cable path
            return
        self._last = self.clock()
        s = self.cur
        trusted = not (sf.crc_present and not sf.crc_ok)   # the firmware only forwards trusted frames; a bad CRC = the cable
        if not trusted:
            self.counters["frames_bad_crc"] += 1
        fn = sf.fn & 0x7FFF
        self.counters["frames"] += 1
        place(s, fn, trusted, self._tj, self._uj)                  # now=None: no air-time cap (a stalled host must not look like garbage)
        if s.first_fn is None or ((fn - s.first_fn) & 0x7FFF) >= s.span:
            pass                                           # outside the span: counted as implausible, never stored
        elif fn in s.frames or (not trusted and fn in s.untrusted):
            s.duplicates += 1
        elif trusted:
            s.frames[fn] = bytes(sf.payload)
            self._live_unit(s, fn, s.frames[fn])
            s.untrusted.pop(fn, None)
        else:
            s.untrusted[fn] = bytes(sf.payload)
        if sf.eos and trusted:
            s.eos_seen = True
            self._end("eos", "ended_eos")
        elif s.span >= self.max_frames:
            self.counters["clamped"] += 1
            self._end("max_duration", "ended_bound", keep_skipping=True)

    def _end(self, why: str, counter: str, *, keep_skipping: bool = False) -> None:
        s, self.cur = self.cur, None
        self._again = self._newest = None
        self._skip = keep_skipping
        if s is None:
            return
        self.counters[counter] += 1
        self.live("end", why=why)
        s.end_reason = why
        if s.span < 3:                                    # a key click or a fragment: not a message
            self.counters["fragments_dropped"] += 1
            return
        self.counters["streams"] += 1
        codec, _fill = s.codec_bytes(self.conceal)
        st = s.stats()
        st["source"] = "dm32_kiss"
        if not s.eos_seen and self.session_hold is not True and st["frames_span"] * FRAME_S >= self.session_s - 2.0:
            # a call this long that ended with no EOS on a radio that cannot hold the session may have been cut by the radio's
            # 30 s host-silence limit (the host must not poll during a call): the tail is lost, and the report says so
            st["session_limit_suspected"] = True
        self._seq += 1
        f = B.RxFrame("voice", s.src, s.dst, voice_frames=codec, voice_mode=s.mode, signal=B.SignalReport(),
                      voice_rx=dict(st), rx_time=self.wall(), simulated=self.simulated,
                      raw_id=f"dm32v:{self._boot}:{self._seq}:{s.src}:{s.dst}")
        self.last = {"src": s.src, "dst": s.dst, "mode": s.mode, "end": why, "span": st["frames_span"],
                     "missing": st["frames_missing"], "tail_unknown": st["tail_unknown"], "seq": self._seq}
        try:
            self.deliver(f)
            self.counters["delivered"] += 1
        except Exception:  # noqa: BLE001
            self.counters["deliver_errors"] += 1

    def health(self) -> dict:
        return {"available": self.available, "unavailable": self.unavailable, "open": self.cur is not None,
                "idle_close_s": self.idle_close_s, "max_frames": self.max_frames, "last": self.last,
                "counters": dict(self.counters)}
