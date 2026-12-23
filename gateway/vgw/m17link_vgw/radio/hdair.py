# SPDX-License-Identifier: MIT
"""HD LIVE calls and HD DATA objects heard by a receive-only SDR, beside the standard M17 receiver. EXPERIMENTAL, off by default
(``radio.rsp1b.hd_live`` / ``hd_data``). It cannot transmit, so it never answers: nobody is told that an object arrived here.

The decoder is ``m17link_sdr.hd_rx.HdReceiver`` and the assembly of objects ``m17link_sdr.hd.Overheard``. It runs in its own thread behind a bounded
queue: when this computer is too slow, HD reception loses samples (counted) and standard M17 reception loses nothing."""
from __future__ import annotations

import collections
import logging
import threading
import time

import numpy as np

from .base import RxFrame, SignalReport

IMBE_BYTES, FRAME_S = 11, 0.04                       # two 20 ms IMBE frames in each 40 ms unit on air
LOST = bytes(IMBE_BYTES)
log = logging.getLogger("m17link_vgw.hdair")


class HdAir:
    QUEUE_S = 4.0

    def __init__(self, rate: float, offset_hz: float, *, voice: bool, data: bool, on_frame, on_object=None, on_live=None, max_call_s: float = 120.0):
        from m17link_sdr.hd import Overheard, call
        from m17link_sdr.hd_rx import HdReceiver
        self.voice_on, self.data_on, self.on_frame = voice, data, on_frame
        self.on_object, self.on_live = on_object or (lambda *a: None), on_live or (lambda *a, **k: None)
        self.rate, self.max_frames, self.simulated, self._call = rate, int(max_call_s / FRAME_S), False, call
        self.rx = HdReceiver(rate, offset_hz, data=data)

        outer = self

        class Keep(Overheard):
            """Overheard, and the checked object itself for the gateway's store."""

            def _finish(self, e, r):
                whole = b"".join(r["frames"][i] for i in range(r["total"]))
                out = super()._finish(e, r)
                if out["state"] == "complete":
                    outer._object(e, whole, out)
                return out
        self.over = Keep()
        self.cur: dict | None = None
        self.last_call: dict | None = None
        self.transfers: collections.OrderedDict = collections.OrderedDict()
        self.counters = {"calls": 0, "calls_unnamed": 0, "voice_frames": 0, "voice_frames_lost": 0, "corrected_bits": 0, "bursts": 0, "objects": 0,
                         "objects_damaged": 0, "duplicates": 0, "interrupted": 0, "refused": 0, "overrun_blocks": 0, "gaps": 0, "errors": 0}
        self.last_error = self.last_refusal = ""
        self._q: collections.deque = collections.deque()
        self._held, self._cv, self._stop, self._seq = 0, threading.Condition(), False, 0
        self._boot = int(time.time() * 1000)
        self._thread = threading.Thread(target=self._run, name="hd-air", daemon=True)
        self._thread.start()

    # ---- input: the SDR's thread ----
    def feed(self, z: np.ndarray) -> None:
        with self._cv:
            if self._held + z.size > self.QUEUE_S * self.rate:
                self.counters["overrun_blocks"] += 1
                if not self._q or self._q[-1] is not None:
                    self._q.append(None)
                return
            self._q.append(z)
            self._held += z.size
            self._cv.notify()

    def discontinuity(self) -> None:
        with self._cv:
            self._q.append(None)
            self._cv.notify()

    def flush(self, timeout: float = 20.0) -> None:
        """A recording ended: wait for what is queued, then end what is open."""
        end = time.monotonic() + timeout
        with self._cv:
            while (self._q or self._held) and time.monotonic() < end and self._thread.is_alive():
                self._cv.wait(0.05)
        self._take(self.rx.reset())

    def close(self) -> None:
        with self._cv:
            self._stop = True
            self._cv.notify()
        if threading.current_thread() is not self._thread:
            self._thread.join(5)
        self._take(self.rx.close())

    def _run(self) -> None:
        while True:
            with self._cv:
                while not self._q and not self._stop:
                    self._cv.wait()
                if self._stop:
                    return
                z = self._q.popleft()
            try:
                if z is None:
                    self.counters["gaps"] += 1
                    self._take(self.rx.reset())
                else:
                    self._take(self.rx.feed(z))
                    self._progress(self.over.tick(self.now))
            except Exception as e:  # noqa: BLE001 - HD reception must not end because of one bad transmission
                self.counters["errors"] += 1
                self.last_error = f"{type(e).__name__}: {e}"[:200]
                log.warning("HD reception: %s", self.last_error)
                self._take(self.rx.reset())
            finally:
                with self._cv:
                    self._held -= 0 if z is None else z.size
                    self._cv.notify_all()

    @property
    def now(self) -> float:
        return (self.rx.y0 + self.rx.y.size) / 48000

    # ---- events ----
    def _take(self, events) -> None:
        for e in events:
            k = e["event"]
            if k == "start":
                self._end("a new call")
                self.cur = {"src": self._call(e["src"]), "dst": self._call(e["dst"]), "late": bool(e["late"]), "frames": [], "lost": [], "corrected": 0,
                            "at": time.time()}
                if self.voice_on:
                    self.on_live("start", src=self.cur["src"], dst=self.cur["dst"], codec="imbe_4400", simulated=self.simulated)
            elif k == "voice":
                self._voice(e)
            elif k == "end":
                self._end(e["why"], e.get("sent"))
            elif k == "refused":
                self.counters["refused"] += 1
                self.last_refusal = str(e["why"])[:120]
            elif self.data_on:
                self.counters["bursts"] += k == "data"
                self._progress(getattr(self.over, k)(e, e["t"]))

    def _voice(self, e) -> None:
        c = self.cur
        if c is None or len(c["frames"]) >= 2 * self.max_frames:
            return
        self.counters["voice_frames"] += 1
        if e["frames"] is None:
            self.counters["voice_frames_lost"] += 1
            c["lost"].append(len(c["frames"]) // 2)
            c["frames"] += [LOST, LOST]
        else:
            c["corrected"] += e["corrected"] or 0
            self.counters["corrected_bits"] += e["corrected"] or 0
            c["frames"] += [bytes(f) for f in e["frames"]]
        if self.voice_on:
            self.on_live("frame", data=None if e["frames"] is None else b"".join(e["frames"]))

    def _end(self, why: str, sent=None) -> None:
        c, self.cur = self.cur, None
        if c is None:
            return
        if self.voice_on:
            self.on_live("end", why=why)
        n, clean = len(c["frames"]) // 2, why == "end words"
        self.last_call = {"src": c["src"], "dst": c["dst"], "codec": "imbe_4400", "frames": n, "lost": len(c["lost"]), "end": why, "at": c["at"]}
        self.counters["calls"] += 1
        if not self.voice_on or n < 3:
            return
        self._seq += 1
        lead = max(0, sent - n) if isinstance(sent, int) else None
        rx = {"frames_span": n, "frames_ok": n - len(c["lost"]), "frames_untrusted": 0, "frames_missing": len(c["lost"]), "frames_lead_missing": lead,
              "duplicates": 0, "out_of_order": 0, "eos_seen": clean, "tail_unknown": not clean, "end_reason": why, "source": "hd_live_sdr",
              "late_entry": c["late"], "lost_at": c["lost"][:4000], "fec_corrected_mean": round(c["corrected"] / max(1, n - len(c["lost"])), 2)}
        self.on_frame(RxFrame("voice", c["src"], c["dst"], voice_frames=b"".join(c["frames"]), voice_mode=4400, voice_codec="imbe_4400", voice_rx=rx,
                              signal=SignalReport(), rx_time=c["at"], simulated=self.simulated, raw_id=f"hdlive:{self._boot}:{self._seq}"))

    def _object(self, e, whole: bytes, out: dict) -> None:
        self.on_object((e["src"], e["session"], e["crc"]), whole, self._call(e["dst"]))

    def _progress(self, events) -> None:
        """What the HD DATA page shows of transfers that are being heard."""
        for e in events:
            k = (e.get("src"), e.get("hd_session"), e.get("object_crc"))
            if e["event"] == "HD_BURST":
                self.transfers.pop(k, None)
                self.transfers[k] = {"from": e["src"], "to": e["dst"], "frames": e["total"], "have": e["have"], "bytes": e["size"], "mcs": e["rate"],
                                     "percent": round(100 * e["have"] / e["total"]), "at": time.time(), "state": "receiving"}
                while len(self.transfers) > 32:
                    self.transfers.popitem(last=False)
            elif e["event"] == "HD_OBJECT":
                self.counters["objects"] += e["state"] == "complete"
                self.counters["duplicates"] += e["state"] == "duplicate"
                self.counters["objects_damaged"] += e["state"] in ("damaged", "unchecked", "too_large")
                self.transfers.pop(k, None)
            elif e["event"] == "HD_INTERRUPTED":
                self.counters["interrupted"] += 1
                if k in self.transfers:
                    self.transfers[k] |= {"state": "interrupted", "why": e["why"]}

    def health(self) -> dict:
        c = self.cur
        return {"live": self.voice_on, "data": self.data_on, "counters": dict(self.counters), "last_call": self.last_call, "last_error": self.last_error,
                "last_refusal": self.last_refusal, "call": {"src": c["src"], "dst": c["dst"], "started": c["at"]} if c else None,
                "queue_s": round(self._held / self.rate, 2)}
