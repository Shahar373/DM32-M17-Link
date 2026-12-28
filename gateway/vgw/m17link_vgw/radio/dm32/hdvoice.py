# SPDX-License-Identifier: MIT
"""HD LIVE through the DM32's cable: IMBE frames both ways, ``[hdlive]`` (docs/fp3/HD_VOICE_SERIAL.md, host contract revision 3). The protocol is
``m17link_hd.liveif.LiveHost``, the firmware session's own; here are the threads, the received call as one voice message, and the questions that
come before a transmission. Codecs are elsewhere (core/live.py): what crosses here are 22-byte units of 40 ms, and never another codec's.

Threads: the serial reader calls ``received``, the event loop ``open/unit/close``, the pump ``step``. Only the pump writes to the line: nothing while a
call is received, and while one is sent only this. Before every call the radio is asked afresh whether it is armed, not inhibited and in HD LIVE
mode (V_HELLO -> V_INFO). A real radio is sent through only with ``real``, the operator's ``hdlive.real_transmit``.

It has run against simulated radios only; docs/fp3/HD_VOICE_SERIAL.md lists what must be measured before a real one is used."""
from __future__ import annotations

import collections
import logging
import threading
import time

from ..base import RadioError, RxFrame

log = logging.getLogger("m17link.hdvoice")
FRAME_S, UNIT, LOST = .04, 22, bytes(22)
MAX_UNITS = int(125 / FRAME_S)                # longest received call that is kept
INFO_S, ANSWER_S, AHEAD = 1.0, 1.0, 8         # for V_INFO; for an answer to our last message; units a queued message runs ahead of real time
CLEAN = ("last_frame", "end_words")


class CallRefused(RadioError):
    """The radio did not take the call. ``code`` is what the pages translate."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code = code


class HdVoice:
    on_late = None                    # () the radio gave up a call of ours: its audio stopped coming (S8-01)
    on_unclean = None                 # (why, unexplained, said) a call ended without "done"; unexplained: not our abort; said: the radio told

    def __init__(self, deliver, live, *, simulated: bool, transmit=False, real=False, max_s=30.0, wall=time.time, clock=time.monotonic):
        self.deliver, self.live, self.simulated = deliver, live, simulated
        self.transmit, self.real = transmit is True, real is True
        self.max_s, self.wall, self.clock = max_s, wall, clock
        self.lock = threading.RLock()
        self._out: collections.deque[bytes] = collections.deque()
        self.counters = {"calls": 0, "units": 0, "units_lost": 0, "corrected_bits": 0, "codec_not_supported": 0, "too_short": 0, "sent": 0, "refused": 0,
                         "aborted": 0, "silence_filled": 0, "errors": 0}
        self.last_rx: dict | None = None
        self.last_tx: dict | None = None
        self.on_read = None                  # LiveHost sets it
        self._boot, self._seq, self.cur, self.tx = int(wall() * 1000), 0, None, None
        self._new()

    def _new(self) -> None:
        from m17link_hd import liveif
        self.L = liveif
        self.host = liveif.LiveHost(self, on_start=self._start, on_unit=self._unit, on_end=self._end, on_tx=self._tx, radio_tx=self.real)
        self.info_at = float("-inf")
        self._out.clear()

    # ---- the cable (HdLink calls these) ----
    def opened(self) -> None:
        with self.lock:
            self._new()

    def closed(self, why: str = "link_lost") -> None:
        with self.lock:
            self._end(why, None)
            self._final("aborted", why, 0, 0)
            self._new()

    def received(self, data: bytes) -> None:
        with self.lock:
            info = self.host.info
            if self.sending and data[2:3] in (b"\xa4", b"\xa5"):     # V_TX_STATE, V_TX_LEVEL: the radio goes on with our call
                self.tx["heard"], self.tx["asked"] = self.clock(), None
            self.host.feed(data)
            if self.host.info is not info:
                self.info_at = self.clock()

    def write(self, data: bytes) -> None:             # LiveHost's transport: queued for the pump
        from m17link import kiss
        self._out.extend(f.payload for f in kiss.Decoder().feed(data))

    @property
    def receiving(self) -> bool:
        return self.host.rx is not None

    @property
    def sending(self) -> bool:
        return self.tx is not None and self.tx["state"] not in ("done", "refused", "aborted", "expired")

    def step(self, client, supported: bool, may_write: bool) -> None:
        """Pump thread, about every 20 ms."""
        with self.lock:
            if not supported:
                return
            now = self.clock()
            self.host.tick(now)
            if self.receiving or not (self.sending or may_write):
                return
            out = list(self._out)
            self._out.clear()
            if out and self.sending:
                self.tx["asked"] = self.tx["asked"] or now
            if self.sending and self.tx["asked"] and now - self.tx["asked"] > ANSWER_S + (0 if self.tx["ended"] is None else self.tx["left"]):
                self._final("aborted", "radio_silent", 0, 0)      # it may be on air: its own limits end it
                self.host.abort()
                self.host.state = self.L.rawif.ABORTED
        for p in out:
            if self.L.rawif.unpack(p)[0] == self.L.BEGIN:
                client.get_status()                           # contract revision 4: a call is taken only right after a request with the next number
            client.send_frame(self.L.PORT, p)

    # ---- readiness ----
    def tx_problem(self) -> str:
        """Why this radio cannot take a call from here, whatever its operator does now; "" when it can."""
        L, i = self.L, self.host.info
        if not self.transmit:
            return "tx_disabled"
        if i is None:
            return "radio_not_ready"
        if i["codec"] != L.IMBE or i["unit"] != UNIT:
            return "codec"
        if not i["flags"] & L.CAN_TX:
            return "firmware_rx_only"
        return "" if self.real or self.simulated and i["flags"] & L.SIMULATED else "real_tx_off"

    def state_problem(self) -> str:
        """What its operator would have to change on the radio."""
        L, f = self.L, (self.host.info or {"flags": 0})["flags"]
        return "tx_inhibited" if f & L.INHIBIT else "radio_mode" if not f & L.LIVE else "radio_not_armed" if not f & L.ARMED else ""

    # ---- sending (event loop; nothing here waits for the line) ----
    def ask(self) -> float:
        """Ask for a new V_INFO. -> the time after which one is an answer."""
        with self.lock:
            if not self.sending and not self.receiving:
                self.write(self.L.pack(self.L.HELLO, b"\1") + self.L.pack(self.L.RX_ENABLE, b"\1"))
            return self.clock()

    def open(self, dst: str) -> None:
        """V_BEGIN, on what the radio said just now. Raises CallRefused."""
        from m17link import bearer
        with self.lock:
            why = self.tx_problem() or self.state_problem() or ("radio_busy" if self.sending else "channel_busy" if self.receiving else "")
            if why:
                self.counters["refused"] += 1
                raise CallRefused(why)
            self.tx = {"state": "asked", "reason": "", "units": 0, "filled": 0, "given": 0, "dst": dst, "at": self.wall(), "asked": None, "ended": None, "left": 0.0,
                       "heard": self.clock()}
            try:
                self.host.begin(bearer.encode_callsign(dst).to_bytes(6, "big"))
            except (RuntimeError, ValueError) as e:      # TransmitDisabled is a RuntimeError
                self.tx = None
                raise CallRefused("radio_not_ready", str(e)) from None

    def unit(self, b: bytes) -> None:
        with self.lock:
            if self.sending and self.tx["ended"] is None and self.tx["given"] * FRAME_S < self.longest_s:
                self.host.unit(b)
                self.tx["given"] += 1

    def close(self, abort: bool = False) -> None:
        with self.lock:
            if not self.sending or self.tx["ended"] is not None and not abort:
                return
            self.tx["ended"] = self.clock()
            if abort or not self.tx["given"]:
                self.tx["ours"] = True                    # an end we asked for is explained (S8-62)
                self._out.clear()                         # speech that waits here is not sent
                self.host.abort()
            else:
                self.tx["left"] = (self.host.waiting + len(self.host.units) - self.host.sent + 4) * FRAME_S + 1
                self.host.end()

    def result(self) -> dict | None:
        with self.lock:
            return self.tx and {k: self.tx[k] for k in ("state", "reason", "units", "filled", "given")}

    @property
    def longest_s(self) -> float:
        return min(self.max_s, (self.host.info or {}).get("longest_s", 30) - 2 * FRAME_S)

    def _tx(self, call, state, reason, units, filled) -> None:
        if self.tx is None or call != self.host.call:
            return
        if state in ("accepted", "on_air"):
            if self.sending:
                self.tx["state"] = state
        else:
            self._final(state, reason, units, filled)

    def _final(self, state, reason, units, filled) -> None:
        if not self.sending:
            return
        on_air = self.tx["state"] == "on_air"
        if reason == "audio_too_late" and self.on_late:
            self.on_late()                                  # first: while the call still counts as ours, nothing else is written
        self.tx.update(state=state, reason=reason, units=units, filled=filled, on_air=on_air or units > 0)
        self.counters["sent" if state == "done" else "refused" if state in ("refused", "expired") else "aborted"] += 1
        self.counters["silence_filled"] += filled
        self.last_tx = {k: self.tx[k] for k in ("state", "reason", "units", "filled", "dst", "at")}
        if not (reason == "audio_too_late" and self.on_late) and state not in ("done", "refused") and self.on_unclean:
            silent = reason in ("radio_silent", "link_lost") and self.tx["given"] > 0      # speech went and no word came back
            unexplained = state == "aborted" and (silent or not self.tx.get("ours"))
            self.on_unclean(f"an HD LIVE call ended as {reason or state}", unexplained, not silent)

    def alive_at(self) -> float:
        """When the radio last showed, by answering, that it goes on with our call: it does that only while it is armed."""
        with self.lock:
            return self.tx["heard"] if self.tx else float("-inf")

    # ---- a received call (lock held: the reader or the pump) ----
    def _start(self, c: dict) -> None:
        from m17link import bearer
        self._end("a_new_call", None)
        name = lambda b: bearer.decode_callsign(int.from_bytes(b, "big"))  # noqa: E731
        if c["codec"] != self.L.IMBE:
            self.counters["codec_not_supported"] += 1             # not played as something else
            return
        self.cur = {"src": name(c["src"]), "dst": name(c["dst"]), "late": c["late"], "joined": c["joined"], "first": None, "units": [], "lost": [], "corrected": 0,
                    "at": self.wall()}
        self._live("start", src=self.cur["src"], dst=self.cur["dst"], codec="imbe_4400", simulated=self.simulated)

    def _unit(self, n: int, data: bytes | None, corrected: int) -> None:
        c = self.cur
        if c is None:
            return
        if c["first"] is None:
            c["first"] = n
        at = (n - c["first"]) & 0xFFFF
        if at < len(c["units"]) or at >= MAX_UNITS:
            return
        while len(c["units"]) < at:
            self._add(None)                                         # its number is missing: lost on the cable
        self._add(data)
        c["corrected"] += corrected
        self.counters["corrected_bits"] += corrected

    def _add(self, data: bytes | None) -> None:
        c = self.cur
        self.counters["units"] += 1
        if data is None:
            self.counters["units_lost"] += 1
            c["lost"].append(len(c["units"]))
        c["units"].append(data or LOST)
        self._live("frame", data=data)

    def _end(self, why: str, units: int | None) -> None:
        c = self.cur
        if c is None:
            return
        if units is not None and c["first"] is not None and 0 < units - c["first"] - len(c["units"]) < 50:
            for _ in range(units - c["first"] - len(c["units"])):
                self._add(None)
        self.cur = None
        self._live("end", why=why)
        n, lost, clean = len(c["units"]), len(c["lost"]), why in CLEAN
        self.counters["calls"] += 1
        self.last_rx = {"src": c["src"], "dst": c["dst"], "units": n, "lost": lost, "end": why, "at": c["at"]}
        if n < 3 or lost == n:
            self.counters["too_short"] += 1
            return
        self._seq += 1
        rx = {"frames_span": n, "frames_ok": n - lost, "frames_untrusted": 0, "frames_missing": lost, "frames_lead_missing": c["first"], "duplicates": 0,
              "out_of_order": 0, "eos_seen": clean, "tail_unknown": not clean, "end_reason": why.replace("_", " "), "source": "hd_live_dm32",
              "late_entry": c["late"] or c["joined"], "lost_at": c["lost"][:4000], "fec_corrected_mean": round(c["corrected"] / (n - lost), 2)}
        self.deliver(RxFrame("voice", c["src"], c["dst"], voice_frames=b"".join(c["units"]), voice_mode=4400, voice_codec="imbe_4400", voice_rx=rx, rx_time=c["at"],
                             simulated=self.simulated, raw_id=f"hdcable:{self._boot}:{self._seq}"))

    def _live(self, kind, **k) -> None:
        try:
            self.live(kind, **k)
        except Exception as e:  # noqa: BLE001 - a listener never costs a recording
            self.counters["errors"] += 1
            log.warning("live audio: %s", type(e).__name__)

    def health(self) -> dict:
        with self.lock:
            i = self.host.info
            return {"info": dict(i) if i else None, "info_age_s": round(self.clock() - self.info_at, 1) if i else None, "receiving": self.receiving,
                    "sending": self.sending, "bad_messages": self.host.bad, "counters": dict(self.counters), "last_rx": self.last_rx, "last_tx": self.last_tx}
