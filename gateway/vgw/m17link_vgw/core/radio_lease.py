# SPDX-License-Identifier: MIT
"""Handing the radio's serial port to another program and taking it back (``fp31.lease`` v1, SHARED_CONTRACTS C3).

    gateway ─release─▶ releasing ─stop confirmed─▶ released ─lock taken─▶ held ─lock freed─▶ returned ─resume─▶ gateway
                           └ stop unconfirmed / cancelled ─▶ gateway          └ nobody came: expired

* The hand-over stops new transmissions, tells the radio to stop and needs its ``confirmed`` (or ``not_connected``),
  holds everything queued, closes the port and releases the lock. An unconfirmed stop refuses the hand-over.
* What waits when the port comes back, queued before or during the lease, is held for an operator.
* The gateway takes the port back only on an explicit ``resume`` (or ``cancel`` of a lease nobody used). A holder that
  dies or disconnects leaves ``returned``: what it did to the radio is unknown, so nothing is resumed by itself.
* ``claim_within_s``: how long the requester has to take the lock before the lease says ``expired``. The port stays
  released unless the request asked for ``resume_if_unclaimed`` and the lock file shows that nobody ever took it.
* The state survives a restart of the gateway: a gateway that starts while a lease is open does not open the radio.
  After a restart it never resumes by itself.
"""
from __future__ import annotations

import asyncio
import os
import time
from typing import Callable

from m17link import lease as sidecar
from m17link.portlock import present
from m17link.devlock import DeviceBusy, DeviceLock, default_run_dir, holder, key_for, lock_path

from ..aio import stop_task

GATEWAY, RELEASING, RELEASED, HELD, RETURNED, EXPIRED, RESUMING = (
    "gateway", "releasing", "released", "held", "returned", "expired", "resuming")
REQUESTERS = tuple(o for o in sidecar.OWNERS if o != "gateway")
KV = "radio.lease"
STOP_WAIT_S = 8.0           # the radio's word on the stop, and a transmission of ours to return
POLL_S = 0.5
CLAIM_DEFAULT_S = 120.0
CLAIM_MAX_S = 900.0


class LeaseError(Exception):
    def __init__(self, code: str, detail: str, status: int = 409):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail, self.status = code, detail, status


class RadioLease:
    def __init__(self, gw):
        self.gw = gw
        self.cfg = gw.cfg
        self._lock = asyncio.Lock()
        self._task: asyncio.Task | None = None
        self._cancel = False
        self._deadline: float | None = None              # monotonic: the claim window
        self._quarantine = None                          # our own lock on a port that did not close (S4-3)
        saved = gw.db.kv_get(KV) or {}
        self.generation = int(saved.get("generation", 0))
        self.state = saved.get("state", GATEWAY)
        self.info = {k: saved.get(k) for k in ("owner", "purpose", "by", "since", "key", "lock_dir", "port", "stamp",
                                                "resume_if_unclaimed", "claim_by", "held_by")}
        if self.state != GATEWAY:
            # an interrupted hand-over or hand-back, or a restart during a lease: nothing is assumed, nothing resumes
            if self.state in (RELEASING, RESUMING):
                self.state = RETURNED
            self.info["resume_if_unclaimed"] = False
            self._block()
            self._persist()

    # ---- what the rest of the gateway asks ----------------------------------------------------------------------
    @property
    def active(self) -> bool:
        """True while the port is not (certainly) the gateway's: it must not be opened and nothing is transmitted."""
        return self.state != GATEWAY

    def applicable(self) -> tuple[bool, str]:
        from ..radio.dm32 import Dm32SerialBackend
        if not isinstance(self.gw.backend, Dm32SerialBackend):
            return False, f"the {self.gw.backend.kind} radio has no serial port to hand over"
        if not self.cfg.radio.dm32.port:
            return False, "no serial port is configured"
        return True, ""

    def snapshot(self) -> dict:
        ok, why = self.applicable()
        i = self.info
        return {"schema": sidecar.SCHEMA, "version": sidecar.VERSION, "available": ok, "why_not": why,
                "state": self.state, "generation": self.generation, "owner": i.get("owner") if self.active else "gateway",
                "purpose": i.get("purpose") if self.active else "", "requested_by": i.get("by") if self.active else "",
                "since": i.get("since"), "claim_by": i.get("claim_by") if self.state == RELEASED else None,
                "held_by": i.get("held_by") if self.state == HELD else None,
                "key": i.get("key") or (key_for(self.cfg.radio.dm32.port) if ok else None),
                "port": i.get("port") or (self.cfg.radio.dm32.port if ok else None),
                "lock_dir": i.get("lock_dir") or (self._lock_dir() if ok else None),
                "extra_lock_dirs": self._extra_dirs() if ok else [], "problem": i.get("problem") or ""}

    # ---- life cycle ---------------------------------------------------------------------------------------------
    def start(self) -> None:
        if self.state == GATEWAY:
            self._describe_gateway()
        self._task = asyncio.create_task(self._watch(), name="radio-lease")

    async def stop(self) -> None:
        t, self._task = self._task, None
        await stop_task(t)
        self._drop_quarantine()

    # ---- requests -----------------------------------------------------------------------------------------------
    async def release(self, owner: str, purpose: str, *, by: str, claim_within_s: float = CLAIM_DEFAULT_S,
                      resume_if_unclaimed: bool = False, abandoned: Callable[[], bool] = lambda: False) -> dict:
        ok, why = self.applicable()
        if not ok:
            raise LeaseError("no_serial_radio", why)
        if owner not in REQUESTERS:
            raise LeaseError("bad_owner", f"owner must be one of {', '.join(REQUESTERS)}", 422)
        if self.state != GATEWAY or self._lock.locked():
            raise LeaseError("lease_busy", f"the cable is not the gateway's now ({self.state}, for {self.info.get('owner')})")
        if self.gw.claim_waiting:
            raise LeaseError("port_busy", "another program holds the radio already")
        async with self._lock:
            self._cancel = False
            self.generation += 1
            self.state = RELEASING
            self.info.update(owner=owner, purpose=str(purpose)[:100], by=by, since=time.time(), held_by=None, stamp=None,
                             claim_by=None, resume_if_unclaimed=bool(resume_if_unclaimed), port=self.cfg.radio.dm32.port,
                             key=key_for(self.cfg.radio.dm32.port), lock_dir=self._lock_dir())
            self._persist()
            self._publish()
            try:
                await self._stop_radio(lambda: self._cancel or abandoned())
            except BaseException as e:
                self._back_to_gateway()
                self.gw.log("warning", "lease", f"hand-over to {owner} refused: {e}")
                raise
            # from here the port is closed: whatever happens, the gateway stays off it until it is resumed
            self.gw.hold_queued()
            try:
                # closed like at a shutdown: on start again, a transfer that was queued or under way waits for the operator
                for what, step in (("HD DATA", lambda: asyncio.to_thread(self.gw.hddata.stop)), ("radio", self.gw.backend.stop)):
                    try:
                        await step()
                    except Exception as e:  # noqa: BLE001 - whether the port is closed is asked below, not assumed
                        self.gw.log("error", "lease", f"{what} did not stop cleanly: {type(e).__name__}: {e}")
            finally:
                why = self.gw.backend.port_problem()
                if why:
                    self._keep_the_port(why)
                else:
                    self.gw.claim.release()
                    sidecar.remove_sidecar(self.info["lock_dir"], self.info["key"])
                    self.gw.backend.set_state("stopped", f"the cable is released for {owner}")
                    wait = max(1.0, min(CLAIM_MAX_S, float(claim_within_s)))
                    self._deadline = time.monotonic() + wait
                    self.state = RELEASED
                    self.info.update(claim_by=time.time() + wait, stamp=self._stamp())
                    self._persist()
                    self._publish()
            if why:
                raise LeaseError("close_failed", f"{why}; the cable is not released. Resume it, or restart the gateway service")
            self.gw.log("info", "lease", f"cable released for {owner} by {by}: {self.info['purpose']}")
        if self._cancel or abandoned():                  # asked for while the port was being closed: nobody will take it
            return await self.cancel(self.generation, by=by)
        return self.snapshot()

    @property
    def stuck(self) -> bool:
        """The port did not close: the hand-over is neither done nor undone."""
        return self.state == RELEASING and bool(self.info.get("problem"))

    async def resume(self, generation: int, *, by: str) -> dict:
        self._check_generation(generation)
        if self.state == GATEWAY:
            return self.snapshot()
        if self.state in (RELEASING, RESUMING) and not self.stuck or self._lock.locked():
            raise LeaseError("lease_busy", f"a hand-over is in progress ({self.state})")
        async with self._lock:
            await self._resume(by)
        return self.snapshot()

    async def cancel(self, generation: int, *, by: str) -> dict:
        """Give the lease up without having used the port. Refused once anything has taken the lock: then ``resume``."""
        self._check_generation(generation)
        if self.state == RELEASING and not self.stuck:
            self._cancel = True
            return self.snapshot()
        if self.state == GATEWAY:
            return self.snapshot()
        async with self._lock:
            self._observe()
            if self.state not in (RELEASED, EXPIRED) and not self.stuck:
                raise LeaseError("lease_used", f"the port has been taken ({self.state}); release it and use resume")
            await self._resume(by)
        return self.snapshot()

    # ---- the hand-over ------------------------------------------------------------------------------------------
    async def _stop_radio(self, abandoned: Callable[[], bool]) -> None:
        gw, b = self.gw, self.gw.backend
        self._block()
        gw.disarm_tx(f"lease:{self.info['by']}")
        b.request_stop("lease", by=self.info["by"])
        end = time.monotonic() + STOP_WAIT_S
        while gw.scheduler.tx_active is not None or gw.ptt.active is not None:
            self._still_wanted(abandoned)
            if time.monotonic() >= end:
                raise LeaseError("tx_active", "a transmission did not end; the cable stays with the gateway")
            await asyncio.sleep(0.05)
        r = b.stop_status()
        while r is not None and r["state"] not in ("confirmed", "not_connected") and time.monotonic() < end:
            self._still_wanted(abandoned)
            await asyncio.sleep(0.05)
            r = b.stop_status()
        if r is not None and r["state"] not in ("confirmed", "not_connected"):
            raise LeaseError("stop_unconfirmed", "the radio did not confirm that it is disarmed; the cable stays with the gateway")
        if r is not None and r.get("packet") == "may_still_go":
            left = (r.get("packet_until") or 0) - time.time()
            if left > 0:                                  # an older image cannot take it back: let it end first
                await asyncio.sleep(min(left, STOP_WAIT_S))
        self._still_wanted(abandoned)

    @staticmethod
    def _still_wanted(abandoned: Callable[[], bool]) -> None:
        if abandoned():
            raise LeaseError("cancelled", "the request was given up before the port was closed")

    async def _resume(self, by: str) -> None:
        """Take the port back. ``_lock`` held."""
        if self.stuck:
            await self._close_again()
        self._observe()
        if self.state == HELD:
            h = self.info.get("held_by") or {}
            raise LeaseError("port_busy", f"the port is held by {h.get('owner') or 'another program'} (pid {h.get('pid')})")
        self.gw.hold_queued()          # also what was queued while the cable was away: an operator releases it
        before = self.state
        self.state = RESUMING
        self._persist()
        try:
            opened = await self.gw.start_radio_for_lease()
        except BaseException as e:
            # whatever was half opened is closed again, and the lease goes back to a state from which resume works
            try:
                await self.gw.backend.stop()
            except Exception as again:  # noqa: BLE001
                self.gw.log("error", "lease", f"closing after a failed hand-back: {again}")
            self.gw.claim.release()
            self.gw.backend.set_state("stopped", "the cable could not be taken back; try again")
            self.state = before
            self._persist()
            self._publish()
            if not isinstance(e, Exception):
                raise
            self.gw.log("error", "lease", f"the radio was not taken back: {type(e).__name__}: {e}")
            raise LeaseError("resume_failed", f"the radio was not taken back ({type(e).__name__}); try again") from e
        if not opened:
            self.state = before
            self._persist()
            raise LeaseError("port_busy", "another program holds the radio")
        owner = self.info.get("owner")
        try:
            await asyncio.to_thread(self.gw.hddata.start)
        except Exception as e:  # noqa: BLE001 - HD DATA is optional; the port is the gateway's again either way
            self.gw.log("error", "lease", f"HD DATA did not start after the cable came back: {type(e).__name__}: {e}")
        finally:
            self._back_to_gateway()          # also when cancelled: the radio is open, so the lease is over
        self.gw.log("info", "lease", f"cable taken back from {owner} by {by}; TX stays disarmed")

    def _back_to_gateway(self) -> None:
        self.state = GATEWAY
        self._deadline = None
        self.info.update(held_by=None, claim_by=None, stamp=None, resume_if_unclaimed=False, problem="")
        self.gw.gate.hold = ""
        self._persist()
        self._describe_gateway()
        self._publish()

    def _block(self) -> None:
        self.gw.gate.hold = f"the radio cable is released for {self.info.get('owner') or 'another program'}"

    def _keep_the_port(self, why: str) -> None:
        """The port may still be open here: nothing else may take it. The state stays ``releasing``."""
        try:
            self._quarantine = DeviceLock(self.info["lock_dir"], self.info["key"], "m17link-vgw").acquire()
        except (DeviceBusy, OSError):
            pass                                          # the transport's own lock is still there
        self.info["problem"] = why
        self.gw.backend.set_state("unavailable", f"the serial port did not close: {why}")
        self._persist()
        self._publish()
        self.gw.log("error", "lease", f"the cable is NOT released: {why}")

    def _drop_quarantine(self) -> None:
        lk, self._quarantine = self._quarantine, None
        if lk is not None:
            lk.release()

    async def _close_again(self) -> None:
        try:
            await self.gw.backend.stop()
        except Exception as e:  # noqa: BLE001
            self.gw.log("error", "lease", f"closing again: {type(e).__name__}: {e}")
        why = self.gw.backend.port_problem()
        if why:
            raise LeaseError("close_failed", f"{why}; restart the gateway service")
        self._drop_quarantine()
        self.gw.claim.release()
        self.info["problem"] = ""
        self.state = RETURNED
        self._persist()

    # ---- watching the lock --------------------------------------------------------------------------------------
    def _lock_dir(self) -> str:
        from ..radio.devlocks import shared_dir
        return self.cfg.radio.dm32.lock_dir or shared_dir(self.cfg) or default_run_dir()

    def _extra_dirs(self) -> list[str]:
        """``radio.extra_lock_dirs`` (the Phase 10 gateway's), without the main one. A requester locks these too. Only one
        that certainly does not exist is left out."""
        seen = {os.path.realpath(self.info.get("lock_dir") or self._lock_dir())}
        out = []
        for x in self.cfg.radio.extra_lock_dirs:
            if x and present(x) and os.path.realpath(x) not in seen:
                seen.add(os.path.realpath(x))
                out.append(x)
        return out

    def _dirs(self) -> list[str]:
        return [self.info.get("lock_dir") or self._lock_dir()] + self._extra_dirs()

    def _holder(self) -> dict | None:
        for d in self._dirs():
            h = holder(lock_path(d, self.info["key"]))
            if h:
                return {"owner": h["owner"], "pid": h["pid"]}
        return None

    def _stamp(self) -> list | None:
        """Changes whenever somebody takes the lock: the owner record is rewritten."""
        p = lock_path(self.info["lock_dir"], self.info["key"])
        try:
            with open(p, "rb") as f:
                return [os.stat(p).st_mtime_ns, f.read(200).decode(errors="replace")]
        except OSError:
            return None

    def _observe(self) -> None:
        """Bring the state up to date with the lock."""
        if self.state not in (RELEASED, HELD, RETURNED, EXPIRED) or not self.info.get("key"):
            return
        self._follow_the_port()
        was, h = self.state, self._holder()
        if h:
            self.state, self.info["held_by"] = HELD, h
        elif was == HELD or was in (RELEASED, EXPIRED) and self._stamp() != self.info.get("stamp"):
            self.state, self.info["held_by"] = RETURNED, None
        elif was == RELEASED and self._deadline is not None and time.monotonic() > self._deadline:
            self.state = EXPIRED
        if self.state != was:
            self._persist()
            self._publish()

    def _follow_the_port(self) -> None:
        """The configured name can lead to another device after a replug; a holder locks what it leads to now (S8-36).
        Followed only when that is certain: the port is there and nobody holds the old lock or the new one."""
        port = self.info.get("port")
        if self.state not in (RELEASED, RETURNED, EXPIRED) or not port or not os.path.exists(port):
            return
        key, old = key_for(port), self.info["key"]
        if key == old or self._holder() or any(holder(lock_path(d, key)) for d in self._dirs()):
            return
        self.info.update(key=key, stamp=None, resume_if_unclaimed=False)
        self.state = RETURNED               # what happened under the new number is not known: nothing resumes by itself
        self.info["stamp"] = self._stamp()
        self._persist()
        self._publish()
        self.gw.log("warning", "lease", f"the cable is {key} now, it was {old}: the lease follows it")

    async def _watch(self) -> None:
        while True:
            await asyncio.sleep(POLL_S)
            try:
                if self._lock.locked() or not self.active:
                    continue
                async with self._lock:
                    self._observe()
                    if self.state == EXPIRED and self.info.get("resume_if_unclaimed"):
                        self.info["resume_if_unclaimed"] = False             # once
                        await self._resume("expiry")
            except Exception as e:  # noqa: BLE001 - watching never stops the gateway
                self.gw.log("error", "lease", f"{type(e).__name__}: {e}")

    # ---- records ------------------------------------------------------------------------------------------------
    def _check_generation(self, generation: int) -> None:
        if generation != self.generation:
            raise LeaseError("stale_lease", f"the lease is at generation {self.generation}, not {generation}")

    def _persist(self) -> None:
        if not self.gw.db.closed:
            self.gw.db.kv_set_durable(KV, {"state": self.state, "generation": self.generation, **self.info})

    def _describe_gateway(self) -> None:
        if self.applicable()[0]:
            d = self._lock_dir()
            try:
                os.makedirs(d, mode=0o750, exist_ok=True)
            except OSError:
                return
            sidecar.write_sidecar(d, key_for(self.cfg.radio.dm32.port), "gateway", "vehicle gateway", yieldable=True,
                                  generation=self.generation)

    def _publish(self) -> None:
        self.gw.bus.publish("lease.state", self.snapshot())
