# SPDX-License-Identifier: MIT
"""Reliable addressed messaging, Gateway side (SIMULATION only; contract: docs/protocol/RELIABLE_MESSAGING.md, section 8).

What this module owns
* **Capability negotiation** per station (``PeerCaps``): "yes" (an operator configured it, or the station acknowledged a
  message), "no" (an operator said so, or repeated messages went unanswered), "unknown". The contract has no capability
  bit on the air yet (its open points), so the negotiation is local and explicit: an unknown station gets exactly one
  transmission that asks for a receipt (a *probe*) and is never repeated; an acknowledgement proves the capability, and only
  then are later messages repeated. Every state is visible (``info()``, ``GET /api/v1/reliable``).
* **Wire ids** (``WireIds``): 16 bit, random start, never reused within 10 minutes, also across a restart.
* **Single retry owner**: the backend declares ``Capabilities.reliable_owner``. Only "gateway" lets the Gateway repeat a
  text; "radio" (the firmware repeats) and "none" (plain SMS) never do. The owner is recorded in the message's evidence at
  the first transmission, a repeat re-checks it, and a text is repeated only from state TRANSMITTED by one function
  (``MessageService._reliable_pump``) that clears the "awaiting" flag before it queues the repeat.
* **Receiver role** (``AckResponder``): a VD text addressed to the gateway's own callsign that asks for a receipt is
  acknowledged (result 0, or 1 for a repeat) after at least ``ack_delay_s``, as its own packet through the same TX gate as
  every transmission (armed, budgets, channel). A broadcast, or a text for someone else, is never acknowledged.

Nothing here keys a radio by itself: every frame goes through ``RadioScheduler.submit``.
"""
from __future__ import annotations

import asyncio
import json
import random
import time
from collections import deque

from ..config import Config
from ..events import EventBus
from ..radio.base import RadioBackend, RxFrame, TxFrame
from ..radio.scheduler import RadioScheduler, TxRefused, TxRejected
from ..storage import Database
from .delivery import VD_ACK, Plan, Policy, plan as make_plan

WIRE_ID_QUIET_S = 600.0            # contract: an id does not repeat within 10 minutes
ACK_QUEUE = 4                      # contract M17L_REL_ACKQ: more acknowledgements waiting are dropped (the sender repeats)
ACK_FINAL = ("local_ptt", "role_withdrawn")   # the radio or the operator took the answer: never tried again
ACK_TRIES = 3                      # contract M17L_REL_ACK_TRIES
ACK_WAIT_S = 12.0                  # G-5b: how long a pending acknowledgement waits for the line / channel before it is dropped
ACK_POLL_S = 0.25                  # how often the wait looks again (a gate check is cheap; it also asks for a fresh channel report)
ACK_LATENCY_KEEP = 200
ACK_PRIO = 3                       # before messages (5): an acknowledgement is the shortest frame and unblocks a sender


class PeerCaps:
    """Per-station acknowledgement capability, kept in the ``kv`` table (survives a restart)."""

    def __init__(self, cfg: Config, db: Database):
        self.cfg, self.db = cfg, db

    def _configured(self) -> set[str]:
        return {s.upper() for s in self.cfg.messaging.reliable.ack_capable_stations}

    def get(self, station: str) -> dict:
        cs = station.upper()
        rec = self.db.kv_get(f"peercap:{cs}") or {}
        if cs in self._configured():
            return {"station": cs, "acks": "yes", "source": "config", "misses": rec.get("misses", 0), "at": rec.get("at")}
        return {"station": cs, "acks": rec.get("acks", "unknown"), "source": rec.get("source", "none"),
                "misses": rec.get("misses", 0), "at": rec.get("at")}

    def _put(self, cs: str, acks: str, source: str, misses: int) -> dict:
        rec = {"acks": acks, "source": source, "misses": misses, "at": time.time()}
        self.db.kv_set(f"peercap:{cs}", rec)
        return self.get(cs)

    def set(self, station: str, acks: str, source: str = "operator") -> dict:
        if acks not in ("yes", "no", "unknown"):
            raise ValueError("acks must be yes, no or unknown")
        return self._put(station.upper(), acks, source, 0)

    def learned(self, station: str) -> dict:
        """The station acknowledged a message: proof. An operator's "no" is not overruled."""
        cs = station.upper()
        cur = self.get(cs)
        if cur["source"] == "operator" and cur["acks"] == "no":
            return cur
        if cur["source"] in ("config", "operator") and cur["acks"] == "yes":
            return cur
        return self._put(cs, "yes", "learned", 0)

    def missed(self, station: str) -> dict:
        """A message ended without any receipt. Consecutive misses demote a learned "yes" to "unknown" (probe again) and
        an unknown station to "no" (plain SMS from now on). An operator's or the configuration's word is not changed."""
        cs = station.upper()
        cur = self.get(cs)
        if cur["source"] in ("operator", "config"):
            return cur
        n = cur["misses"] + 1
        if n >= self.cfg.messaging.reliable.no_ack_after:
            return self._put(cs, "unknown" if cur["acks"] == "yes" else "no", "misses", 0)
        return self._put(cs, cur["acks"], cur["source"], n)

    def all(self) -> list[dict]:
        out = {}
        for r in self.db.all("SELECT key FROM kv WHERE key LIKE 'peercap:%'"):
            cs = r["key"].split(":", 1)[1]
            out[cs] = self.get(cs)
        for cs in self._configured():
            out.setdefault(cs, self.get(cs))
        return sorted(out.values(), key=lambda d: d["station"])


class WireIds:
    """16 bit ids with a random start, not reused within ``WIRE_ID_QUIET_S`` (also across a restart)."""
    KEY = "reliable:wire_recent"

    def __init__(self, db: Database, rng: random.Random | None = None):
        self.db = db
        self.rng = rng or random.SystemRandom()
        self._recent: deque[tuple[float, int]] = deque(tuple(x) for x in (db.kv_get(self.KEY) or []))

    def alloc(self, now: float | None = None) -> int:
        now = time.time() if now is None else now
        while self._recent and now - self._recent[0][0] > WIRE_ID_QUIET_S:
            self._recent.popleft()
        used = {i for _, i in self._recent}
        for _ in range(64):
            i = self.rng.randrange(1, 65536)
            if i not in used:
                break
        else:                                   # 65,535 ids and at most a few hundred in the window: not reachable in practice
            raise RuntimeError("no free wire id")
        self._recent.append((now, i))
        del_n = max(0, len(self._recent) - 4096)
        for _ in range(del_n):
            self._recent.popleft()
        self.db.kv_set(self.KEY, [list(x) for x in self._recent])
        return i


class Reliable:
    def __init__(self, cfg: Config, db: Database, bus: EventBus, sched: RadioScheduler, backend: RadioBackend,
                 rng: random.Random | None = None):
        self.cfg, self.db, self.bus, self.sched, self.backend = cfg, db, bus, sched, backend
        self.caps = PeerCaps(cfg, db)
        self.ids = WireIds(db, rng)
        self.responder = AckResponder(self)
        if hasattr(backend, "ack_gate"):
            # a backend whose radio stops acknowledging while we hold the gateway role asks, every 0.5 s, whether the Gateway
            # could really send an acknowledgement now (TX gate: enabled, armed, not inhibited, budgets). No arm request is made.
            def _gate() -> tuple[bool, str]:
                d = self.sched.gate.check(self.backend.device_inhibited(), (True, ""))
                return d.allowed, d.detail or d.reason
            backend.ack_gate = _gate
        self.counters = {"planned_vd": 0, "planned_plain": 0, "probes": 0, "retries": 0, "receipts": 0,
                         "receipts_duplicate": 0, "rejected": 0, "ack_ignored": 0, "ack_repeated": 0,
                         "missed": 0, "retry_blocked_owner": 0}

    @property
    def rcfg(self):
        return self.cfg.messaging.reliable

    @property
    def enabled(self) -> bool:
        return bool(self.rcfg.enabled)

    def owner(self) -> str:
        """Who may repeat an unanswered text on this backend now ("gateway" | "radio" | "none")."""
        try:
            return self.backend.capabilities().reliable_owner or "none"
        except Exception:  # noqa: BLE001
            return "none"

    def owner_reason(self) -> str:
        try:
            return self.backend.capabilities().reliable_reason or ""
        except Exception:  # noqa: BLE001
            return "the backend did not answer"

    def policy(self) -> Policy:
        yes = {c["station"] for c in self.caps.all() if c["acks"] == "yes"}
        return Policy(enabled=self.enabled, ack_timeout_s=self.rcfg.ack_timeout_s, max_attempts=self.rcfg.max_attempts,
                      ack_capable=frozenset(yes), linear_window=True)

    def plan(self, dst: str, text: str) -> Plan:
        owner = self.owner()
        peer = self.caps.get(dst)["acks"] if dst and not dst.startswith("@") else "no"
        p = make_plan(self.policy(), dst=dst, text=text, backend_can_ack=owner != "none", peer_acks=peer,
                      retry_owner=owner, probe_unknown=self.rcfg.unknown_peers == "probe")
        self.counters["planned_vd" if p.mode == VD_ACK else "planned_plain"] += 1
        if p.probe:
            self.counters["probes"] += 1
        return p

    def start(self, station: str, p: Plan) -> dict:
        """The reliable record kept in the message's evidence (the single source of truth for retries)."""
        return {"mode": p.mode, "wire_id": self.ids.alloc(), "owner": p.owner, "retries": bool(p.retries),
                "probe": bool(p.probe), "tx": 0, "max": self.rcfg.max_attempts, "awaiting": False, "due_at": None,
                "peer_acks": self.caps.get(station)["acks"], "reason": p.reason}

    def window_s(self, tx: int) -> float:
        return self.rcfg.ack_timeout_s * max(1, tx)

    def info(self) -> dict:
        return {"enabled": self.enabled, "owner": self.owner(), "owner_reason": self.owner_reason(),
                "backend": self.backend.kind, "allow_physical": self.rcfg.allow_physical, "ack_timeout_s": self.rcfg.ack_timeout_s,
                "max_attempts": self.rcfg.max_attempts, "unknown_peers": self.rcfg.unknown_peers,
                "no_ack_after": self.rcfg.no_ack_after, "send_acks": self.rcfg.send_acks,
                "peers": self.caps.all(), "counters": dict(self.counters), "responder": self.responder.info(),
                "simulation_only": True,
                "note": "only a backend that reports reliable_owner other than none takes part; physical backends send plain SMS"}

    async def stop(self) -> None:
        await self.responder.stop()


class AckResponder:
    """Receiver role: acknowledge a VD text addressed to the gateway (contract section 8)."""

    def __init__(self, rel: Reliable):
        self.rel = rel
        self._pending: dict[tuple[str, int], asyncio.Task] = {}
        self.latency: list[dict] = []
        self.counters = {"scheduled": 0, "sent": 0, "coalesced": 0, "dropped_queue": 0, "refused": 0, "gave_up": 0,
                         "ignored_broadcast": 0, "ignored_other_dst": 0, "ignored_off": 0}

    def info(self) -> dict:
        return {"pending": len(self._pending), **self.counters, "latency": self.latency[-20:]}

    def respond(self, f: RxFrame, duplicate: bool) -> str:
        rel = self.rel
        if not (rel.enabled and rel.rcfg.send_acks):
            self.counters["ignored_off"] += 1
            return "off"
        if not f.ackreq or f.vd_id is None:
            return "no_ackreq"
        dst = (f.dst or "").upper()
        if dst.startswith("@") or dst in ("", "ALL"):
            self.counters["ignored_broadcast"] += 1
            return "broadcast"
        if dst != self.rel.cfg.gateway.callsign.upper():
            self.counters["ignored_other_dst"] += 1
            return "not_for_us"
        if rel.owner() == "none":
            self.counters["ignored_off"] += 1
            return "backend_cannot_ack"
        key = (f.src.upper(), int(f.vd_id))
        if key in self._pending:
            self.counters["coalesced"] += 1                 # the same message again before the first answer left: one answer
            return "coalesced"
        if len(self._pending) >= ACK_QUEUE:
            self.counters["dropped_queue"] += 1             # the sender's repeat asks again
            return "dropped"
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return "no_loop"
        self.counters["scheduled"] += 1
        self._pending[key] = loop.create_task(self._send(key, 1 if duplicate else 0), name=f"ack-{key[0]}-{key[1]}")
        return "scheduled"

    async def _send(self, key: tuple[str, int], result: int) -> None:
        """One acknowledgement, bounded in time. A gate refusal that is only a matter of time (the line is busy with an incoming
        stream, the channel report is not fresh yet, the radio session is catching up) is waited out until ``ACK_WAIT_S``
        after the text arrived, polling every ``ACK_POLL_S``; it is not a transmission attempt. At most ``ACK_TRIES`` frames
        are sent. Past the deadline the answer is dropped (``gave_up``): the sender's repeat asks again, and the Gateway
        never invents a late success."""
        rel = self.rel
        src, vid = key
        t0 = time.monotonic()
        tl = {"queued": 0.0}
        deadline = t0 + ACK_WAIT_S
        try:
            await asyncio.sleep(rel.rcfg.ack_delay_s + (vid % 4) * 0.1)      # contract: 400 ms + id mod 4 x 100 ms
            tl["delay_done"] = time.monotonic() - t0
            sent_tries = 0
            while True:
                d = rel.sched.check(channel=True)
                if d.allowed:
                    if rel.owner() == "none":       # asked again at the hand-over: the radio answers now, nothing is kept
                        self._record(key, tl, "not_owner", sent_tries)
                        return
                    tl.setdefault("gate_ok", time.monotonic() - t0)
                    frame = TxFrame("ack", rel.cfg.gateway.callsign, src, payload=bytes([result]), vd_id=vid,
                                    ref=f"ack:{src}:{vid}")
                    sent_tries += 1
                    try:
                        res = await rel.sched.submit(frame, prio=ACK_PRIO)
                        if res.ok:
                            self.counters["sent"] += 1
                            if self._pending.get(key) is asyncio.current_task():
                                self._pending.pop(key, None)  # the answer has left: a repeat from here on is a new copy
                            tl["sent"] = time.monotonic() - t0
                            tl["tx_s"] = round(res.ended_at - res.started_at, 3)
                            self._record(key, tl, "sent", sent_tries)
                            return
                        if res.ambiguous:       # it may be on air: the sender's own repeat asks again, we do not
                            self._record(key, tl, "unknown", sent_tries)
                            return
                    except TxRefused as e:
                        if e.decision.reason in ACK_FINAL:
                            self._record(key, tl, e.decision.reason, sent_tries)
                            return
                    except TxRejected:
                        pass
                    if sent_tries >= ACK_TRIES:
                        break
                else:
                    self.counters["waited"] = self.counters.get("waited", 0) + 1
                    tl["last_refusal"] = d.reason
                self.counters["refused"] += 1
                if time.monotonic() >= deadline:
                    break
                await asyncio.sleep(ACK_POLL_S)
            self.counters["gave_up"] += 1                   # contract: then the sender's repeat asks again (no voice fallback here)
            self._record(key, tl, "gave_up", sent_tries)
        except asyncio.CancelledError:
            raise
        finally:
            if self._pending.get(key) is asyncio.current_task():     # not the entry of a newer copy
                self._pending.pop(key, None)

    def _record(self, key, tl: dict, outcome: str, tries: int) -> None:
        """Instrumented ACK latency, seconds from the moment the text reached the responder (bounded ring)."""
        row = {"peer": key[0], "id": key[1], "outcome": outcome, "tries": tries,
               **{k: (round(v, 3) if isinstance(v, float) else v) for k, v in tl.items()}}
        self.latency.append(row)
        del self.latency[:-ACK_LATENCY_KEEP]

    async def stop(self) -> None:
        tasks = list(self._pending.values())
        for t in tasks:
            t.cancel()
        for t in tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        self._pending.clear()


def evidence_of(row: dict) -> dict:
    try:
        return json.loads(row.get("evidence") or "{}")
    except ValueError:
        return {}
