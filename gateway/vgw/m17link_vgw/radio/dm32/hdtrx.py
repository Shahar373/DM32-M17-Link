# SPDX-License-Identifier: MIT
"""HD DATA in both directions over the DM32's raw frames (HDRAW version 1). A real radio is sent through only with
``real_tx``, which the gateway takes from ``[hddata] real_transmit`` and nothing else sets; without it both the line and the radio must say
"simulated". It has run against simulated radios only.

Nothing of the protocol is implemented here. ``TrxSession`` is ``RxSession`` (the line, the greetings, the receiving half) with the package's full
``Station`` (queue, ARQ, store) in place of its listener. What this file adds is what a real cable and a real operator need:

* a burst leaves only when the gateway's gate agrees (``permit``) and the radio has just said, for this burst (STATUS_GET), that it is armed, not
  inhibited, in HD DATA mode and free;
* what is known about a burst comes from the radio's TX_STATE only. ``stage`` keeps the steps apart:
  queued -> submitted (written to the cable) -> radio_accepted -> on_air -> transmitted -> delivered;
* a lost cable or a restarted radio is treated exactly like a restart of this program: what was running becomes INTERRUPTED or UNKNOWN, what was
  waiting becomes HELD, and nothing leaves by itself afterwards;
* the operator's PTT ends a burst and keeps us quiet for a while; a queued object that waited too long is not sent any more."""
from __future__ import annotations

import heapq
import itertools
import logging
import math
import random
import time

from m17link import bearer
from m17link_hd import rawif
from m17link_hd import wire as W
from m17link_hd.arq import CANCELLED, SENDING, WAITING
from m17link_hd.rxsession import RxSession
from m17link_hd.station import Station
from m17link_hd.store import HELD, QUEUED

log = logging.getLogger("m17link_vgw.hddata")
PTT_QUIET_S = 10.0                 # after the operator took the radio
STATUS_FRESH_S, STATUS_WAIT_S, STATUS_TRIES = 1.0, 1.0, 3
STAGES = ("queued", "submitted", "radio_accepted", "on_air", "transmitted")


class RadioStation(Station):
    BLOCK_RETRY_S = 1.0

    def __init__(self, *a, **k):
        self.stage: dict[int, str] = {}            # job id -> how far its present burst got, as the radio reports it
        self.taken_over = -1e9
        self.status_at = self.asked_at = -math.inf  # the radio's last STATUS, and our last question
        self.unanswered = 0
        self.fresh: dict[int, float] = {}          # job id -> when the operator released it; otherwise its age counts from its making
        super().__init__(*a, **k)
        self.radio.on_status = self._on_status

    # ---- STATUS_GET (host contract): before every burst, once a second while something waits, and when the end of a burst was not reported ----
    def _status_known(self) -> bool:
        """Asks when the last answer is old. False: wait for the answer, which calls ``_kick`` again."""
        i, now = self.radio.info, self.clock()
        if not i or not i["flags"] & rawif.CAP_TX or not i["flags"] & rawif.CAP_STATUS or now - self.status_at < STATUS_FRESH_S:
            return True                                                    # nothing to ask, or it was: ``permit`` judges
        if now - self.asked_at >= STATUS_WAIT_S:
            if self.asked_at > self.status_at:
                self.unanswered += 1
            self.asked_at = now
            self.radio.status()
        self._later(STATUS_WAIT_S)
        return self.unanswered >= STATUS_TRIES

    def _on_status(self, s):
        self.status_at, self.unanswered = self.clock(), 0
        if self.tx and s["last"] and s["last"][0] == self.tx[0] and s["last"][1] in rawif.FINAL:
            self._on_tx(*s["last"], -math.inf)                             # its TX_STATE got lost on the cable
        self.at(0, self._kick)

    def _kick(self):
        if (not self.tx and not self.stopped and (self.answers or self.cancels or self.active or any(j.state == QUEUED for j in self.jobs.values()))
                and not self._status_known()):
            return
        super()._kick()

    def _lost(self, burst):
        if self.tx and self.tx[0] == burst:
            self.asked_at = self.clock()
            self.radio.status()
            self.at(STATUS_WAIT_S, lambda: super(RadioStation, self)._lost(burst))

    def status_problem(self) -> str:
        """What the radio's STATUS has against a burst now."""
        if not self.radio.info["flags"] & rawif.CAP_STATUS:
            return "firmware_too_old"
        if self.clock() - self.status_at > STATUS_FRESH_S + .5:
            return "radio_silent" if self.unanswered >= STATUS_TRIES else "asking_radio"
        s = self.radio.last_status
        return ("hd_data_off" if not s["running"] else "tx_inhibited" if s["inhibit"] else "radio_not_armed" if not s["armed"] else
                "radio_busy" if s["waiting"] or s["on_air"] or not s["free"] else "channel_busy" if s["channel_busy"] else "")

    def _put(self, m, job, tries, asked=False):
        ok = super()._put(m, job, tries, asked)
        if ok:
            self.status_at = -math.inf                                     # the next burst needs its own answer
            n = self.tx[0]                                                 # no final report by then: the radio knows the end of its last burst
            self.at(W.air_s(2 + (len(m.frames) if isinstance(m, W.Data) else 0)) + 2.5, lambda: self.tx and self.tx[0] == n and self.radio.status())
        if ok and job:
            self.stage[job.id] = "submitted"
            self._changed(job)
        return ok

    def _on_tx(self, burst, state, reason, t):
        aborted, before = 0.0, self.stats["tx_air_s"]
        if self.tx and self.tx[0] == burst:
            m, j = self.tx[1], self.tx[2]
            if j:
                step = {rawif.ACCEPTED: "radio_accepted", rawif.ON_AIR: "on_air", rawif.DONE: "transmitted"}.get(state, "queued")
                self.stage[j.id] = "unknown" if reason == "no_report" else step
                if state in (rawif.ACCEPTED, rawif.ON_AIR):
                    self._changed(j)
            if state == rawif.ABORTED:
                self.stats["aborted"] = self.stats.get("aborted", 0) + 1
                aborted = W.air_s(2 + (len(m.frames) if isinstance(m, W.Data) else 0))     # at most this was on air
                if reason == "operator_took_over":
                    self.taken_over = self.clock()
        super()._on_tx(burst, state, reason, t)
        if aborted and self.stats["tx_air_s"] == before:         # host contract revision 1 and later count it themselves
            self.stats["tx_air_s"] += aborted

    def cancel(self, i):
        on_air = self.tx is not None and self.tx[2] is not None and self.tx[2].id == i
        super().cancel(i)
        if on_air:
            self.radio.abort()

    def expire(self, ttl_s: float):
        """Whatever waited too long and was never on air, the first in the queue too, is not sent any more."""
        now = self.store.wall()
        for j in list(self.jobs.values()):
            if (j.state in (QUEUED, SENDING, WAITING) and not j.air_s and not (self.tx and self.tx[2] is j)
                    and now - max(j.created, self.fresh.get(j.id, 0)) > ttl_s):
                if self.active is j:
                    self.active = None
                j.sender = j.unsent = None                                 # nobody heard of it: there is nothing to take back
                j.blocked = "expired"
                self._to(j, CANCELLED)

    def release(self, i):
        self.fresh[i] = self.store.wall()
        super().release(i)

    def snapshot(self, j) -> dict:
        d = super().snapshot(j)
        st = self.stage.get(j.id, "queued")
        if d["final"]:
            st = d["state"].lower()
        elif j.state in (QUEUED, HELD):
            st = j.state.lower()
        elif j.state == WAITING and st == "queued":
            st = "waiting_for_answer"
        left = max(0, d["bytes"] - d["bytes_confirmed"])
        d["stage"] = st
        if d["blocked"] == "asking_radio":
            d["blocked"] = ""                                              # for some milliseconds before each burst: nothing to tell
        d["missing"] = sorted(j.sender.missing)[:88] if j.sender and not d["final"] else []
        d["eta_s"] = round(8 * left / d["rate_bps"], 1) if d["rate_bps"] and not d["final"] else None
        return d


class TrxSession(RxSession):
    backend, receive_only = "raw frames", False

    def __init__(self, me: str, transport, path=":memory:", on_event=None, clock=time.monotonic, thread=True, *, permit=None, note_tx=None,
                 receipts=True, queue_ttl_s=1800.0, real_tx=False):
        self.real_tx = real_tx is True
        self._timers, self._n = [], itertools.count()
        self._ask, self.note_tx, self._noted, self.receipts, self.queue_ttl_s = permit, note_tx, 0.0, receipts, queue_ttl_s
        self._rebuild, self._why, self.resets, self.errors, self.last_error = "", "", 0, 0, ""
        super().__init__(me, transport, path, on_event, clock, thread=False)
        self.station.stop()
        self._build()
        if thread:
            import threading
            self._thread = threading.Thread(target=self._run, name="hddata-trx", daemon=True)
            self._thread.start()

    # ---- the station -----------------------------------------------------------------------------------------------------
    def _build(self):
        self._timers.clear()
        self.store.base = self.store.up                         # the station's uptime goes on where the one before stopped
        self.station = RadioStation(bearer.encode_callsign(self.me), self, self.store, self.clock, self._at, permit=self._permit, answer=self.receipts, radio_tx=self.real_tx,
                                    on_event=lambda k, i: self._events.append((k, self._named(i))))
        self._noted = 0.0
        self.radio, take = self.station.radio, self.station.radio.on_rx
        self.radio.burst = random.randrange(1 << 16)            # a radio does not send again what it takes for a repeat of its last burst
        self._answers = 0

        def burst(frames, started):
            if self.info_problem():
                self.line["early_bursts"] += 1
            else:
                take(frames, started)
        self.radio.on_rx = burst

    def _at(self, delay, call):
        heapq.heappush(self._timers, (self.clock() + max(0.0, delay), next(self._n), call))

    def reopened(self):
        self._rebuild = "the cable was connected again"
        super().reopened()

    def lost(self):
        """The cable went away."""
        self._rebuild = "the cable was lost"
        with self._wake:
            self._wake.notify_all()

    def not_sent(self, burst: int):
        """The line never became free for this burst: it was never given to the radio."""
        self._at(0, lambda: self.station._on_tx(burst, rawif.EXPIRED, "line_not_free", -1e9))

    # ---- may we send? -----------------------------------------------------------------------------------------------------
    def tx_problem(self) -> str:
        """Why this radio cannot take a burst now; "" = it can. The gateway's own gate is asked separately."""
        i = self.radio.info
        if self._rebuild:
            return "radio_disconnected"
        if i is None or self.info_problem() or self.radio_state() != "listening":
            return "radio_not_ready"
        if not i["flags"] & rawif.CAP_TX:
            return "tx_not_in_this_firmware"
        if not self.real_tx and not (self.simulated and i["flags"] & rawif.CAP_SIMULATED):
            return "real_tx_off"
        if not i["flags"] & rawif.CAP_STATUS:
            return "firmware_too_old"
        if self.clock() - self.station.taken_over < PTT_QUIET_S:
            return "operator_took_over"
        return ""

    def _permit(self, seconds: float) -> str:
        return self.tx_problem() or (self._ask(seconds) if self._ask else "") or self.station.status_problem()

    @property
    def can_send(self) -> bool:
        """A transmitter that this program may use, whether or not it is free at this moment."""
        return self.tx_problem() in ("", "operator_took_over")

    @property
    def sending(self) -> bool:
        return self.station.tx is not None

    # ---- the thread -----------------------------------------------------------------------------------------------------------
    def tick(self):
        with self._lock:
            if self._stop:
                return
            if self._rebuild:
                st = self.station
                if st.tx or st.active or any(j.state == QUEUED for j in st.jobs.values()) or st.answers or st.cancels:
                    self.resets += 1
                    self.station.stopped = True
                    self._build()
                    for j in self.station.jobs.values():
                        if j.sender and j.sender.reason == "program_restarted" and j.id not in self.station.stage:
                            self.station._changed(j)
                self._rebuild = ""
        super().tick()
        with self._lock:
            if self._stop:
                return
            flags = (self.radio.info or {}).get("flags", 0)
            self.station.rx.answer = bool(self.receipts and flags & rawif.CAP_TX)     # a receive-only radio: no answers are prepared
            for _ in range(200):
                if not self._timers or self._timers[0][0] > self.clock():
                    break
                heapq.heappop(self._timers)[2]()
            self.station.expire(self.queue_ttl_s)
            air = self.station.stats["tx_air_s"]
            if self.note_tx and air > self._noted:
                self.note_tx(air - self._noted)
                self._noted = air
            why = self.tx_problem()
            if why != self._why:
                self._why = why
                self._events.append(("radio", {"tx_problem": why}))
        self._flush()

    def _run(self):
        while not self._stop:
            try:
                self.tick()
            except Exception as e:  # noqa: BLE001 - one object must not end HD DATA until the next restart
                self.errors += 1
                self.last_error = f"{type(e).__name__}: {e}"[:200]
                log.exception("HD DATA")
                with self._lock:
                    self._rebuild = "internal_error"                       # as after a lost cable: what ran is INTERRUPTED or UNKNOWN, the rest HELD
            with self._wake:
                wait = min(.25, max(.005, self._timers[0][0] - self.clock())) if self._timers else .25
                if not self._in and not self._stop and not self._rebuild:
                    self._wake.wait(wait)

    # ---- the operator's actions -------------------------------------------------------------------------------------------------
    def send(self, obj, to: str, mcs: int | None = None) -> int:
        return self._do(lambda: self.station.send(bearer.encode_callsign(to.upper()), obj, mcs))

    def cancel(self, i): self._do(lambda: self.station.cancel(i))
    def resume(self, i): self._do(lambda: self.station.resume(i))
    def release(self, i): self._do(lambda: self.station.release(i))
    def send_again(self, i, mcs=None): return self._do(lambda: self.station.send_again(i, mcs))

    def _status_view(self) -> dict | None:
        s, at = self.radio.last_status, self.station.status_at
        return s and {k: s[k] for k in ("mode", "armed", "inhibit", "running", "channel_busy", "free")} | {
            "age_s": round(self.clock() - at, 1) if at > -math.inf else None}

    def snapshot(self) -> dict:
        with self._lock:
            why = self.tx_problem()
            return super().snapshot() | {"tx": {"can_send": self.can_send, "problem": why, "sending": self.sending, "status": self._status_view(), "resets": self.resets, "errors": self.errors,
                                                "last_error": self.last_error}}
