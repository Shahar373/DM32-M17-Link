# SPDX-License-Identifier: MIT
"""Contract C3 (`fp31.lease` v1) from the CPS and Studio side, matching Session 4's gateway (enabling commit 8dfc806).

`SerialLease` takes a port that no gateway manages: the `devlock` first, then the sidecar. The lock directory, key,
lock owner text and sidecar fields are the ones of Session 4's `m17link.lease.hold_port`.

`gateway_port` takes the cable from a running gateway on this computer:

    release(owner, purpose) -> generation, port, lock_dir
    lock in exactly that directory, check that the lease is still ours, use the port
    unlock, resume(generation), check that the gateway has the port again

There is no fallback. If anything about the ownership is uncertain, the port is not opened, and the error says what
state the gateway was left in. The gateway never resumes by itself once somebody held the lock; after a crash,
`pending_lease` and `resume_pending` let a person finish the job."""
from __future__ import annotations

import contextlib
import datetime
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid

from .. import devlock

OWNERS = ("updater", "cps", "studio", "diagnostics", "manual")
PREFIX = "/api/v1/radio/lease"


class LeaseError(RuntimeError):
    """`code` is stable. `restored`: True the gateway has the port, False it does not, None nobody knows."""

    def __init__(self, code: str, detail: str = "", *, restored: bool | None = None, state: str | None = None):
        super().__init__(detail or code)
        self.code, self.detail, self.restored, self.state = code, detail, restored, state


class SerialLease:
    def __init__(self, port: str, purpose: str, *, run_dir: str | None = None, extra_dirs: tuple = (),
                 owner: str = "cps", generation: int = 0, wait_s: float = 0.0):
        if owner not in OWNERS:
            raise ValueError(f"unknown lease owner {owner!r}")
        self.key = devlock.key_for(port)
        self.dirs = list(dict.fromkeys([run_dir or devlock.default_run_dir(), *extra_dirs]))
        self.purpose, self.owner, self.generation, self.wait_s = str(purpose)[:100], owner, int(generation), wait_s
        self._locks: list[devlock.DeviceLock] = []

    @property
    def held(self) -> bool:
        return bool(self._locks)

    def _sidecar(self, d: str) -> str:
        return os.path.join(d, f"m17link-{self.key}.lease.json")

    def acquire(self) -> "SerialLease":
        try:
            for d in self.dirs:
                self._locks.append(devlock.DeviceLock(d, self.key, f"m17link-{self.owner}").acquire(wait_s=self.wait_s))
        except (devlock.DeviceBusy, OSError) as e:
            self.release()
            raise LeaseError("lease_busy", str(e)) from e
        info = {"schema": "fp31.lease", "version": 1, "key": self.key, "owner": self.owner, "pid": os.getpid(),
                "since": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "purpose": self.purpose, "yieldable": False, "generation": self.generation}
        for d in self.dirs:
            with contextlib.suppress(OSError):     # the lock is what counts; the sidecar is information
                _write_json(self._sidecar(d), info)
        return self

    def release(self) -> None:
        if self._locks:
            for d in self.dirs[:len(self._locks)]:
                with contextlib.suppress(OSError):
                    os.remove(self._sidecar(d))
        while self._locks:
            self._locks.pop().release()

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()


def _write_json(path: str, value: dict) -> None:
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f)
    os.replace(tmp, path)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


def http_transport(base_url: str, token: str, *, timeout: float = 40.0):
    """A transport with an admin API token. Loopback only: the cable and its lock are on the gateway's computer."""
    u = urllib.parse.urlsplit(base_url)
    if u.scheme not in ("http", "https") or u.hostname not in ("127.0.0.1", "localhost", "::1") or u.username:
        raise LeaseError("lease_not_local", "the gateway must be on this computer (a loopback address)", restored=True)
    base = f"{u.scheme}://{u.netloc}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    def request(method: str, path: str, body: dict | None = None):
        req = urllib.request.Request(base + path, method=method,
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        try:
            with opener.open(req, timeout=timeout) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.load(e)
            except ValueError:
                return e.code, {}
    return request


class GatewayHandover:
    """`request(method, path, body) -> (status, json)` carries the authentication (admin Bearer, or cookie + CSRF).
    A transport failure is an OSError or ValueError."""

    def __init__(self, request):
        self.request = request

    def _call(self, method: str, path: str, body: dict | None = None):
        try:
            status, data = self.request(method, PREFIX + path, body)
        except (OSError, ValueError) as e:
            raise LeaseError("gateway_unreachable", str(e)) from e
        return status, data if isinstance(data, dict) else {}

    def _refusal(self, status: int, data: dict) -> LeaseError:
        code = {401: "lease_unauthorized", 403: "lease_forbidden"}.get(status) or str(data.get("error") or "")
        return LeaseError(code or "lease_refused", str(data.get("detail") or f"HTTP {status}"))

    def state(self) -> dict:
        status, data = self._call("GET", "")
        if status != 200 or data.get("schema") != "fp31.lease" or not isinstance(data.get("generation"), int):
            raise self._refusal(status, data) if status != 200 else LeaseError("lease_refused", "not a lease answer")
        return data

    def release(self, owner: str, purpose: str, *, claim_within_s: float = 120.0) -> dict:
        """The snapshot of a lease that is ours and released, or LeaseError."""
        if owner not in OWNERS:
            raise ValueError(f"unknown lease owner {owner!r}")
        mark = f"{str(purpose)[:80]} #{uuid.uuid4().hex[:10]}"     # tells our lease from anybody else's
        body = {"owner": owner, "purpose": mark, "claim_within_s": claim_within_s, "resume_if_unclaimed": False}
        try:
            status, data = self._call("POST", "/release", body)
        except LeaseError as e:
            raise self._after_lost_answer(mark, e) from e
        if status >= 500:
            raise self._after_lost_answer(mark, self._refusal(status, data))
        if status != 200:
            err = self._refusal(status, data)
            err.restored = True if err.code in ("stop_unconfirmed", "tx_active", "cancelled") else None
            raise err
        gen = data.get("generation")
        if not (isinstance(gen, int) and data.get("state") == "released" and data.get("owner") == owner
                and data.get("purpose") == mark and data.get("port") and data.get("lock_dir") and data.get("key")):
            raise self._after_lost_answer(mark, LeaseError("lease_refused", "the answer is not a released lease of ours"))
        return data

    def _after_lost_answer(self, mark: str, cause: LeaseError) -> LeaseError:
        """The request may or may not have released the cable. Give back only a lease that carries our own mark."""
        try:
            s = self.state()
            if s.get("purpose") != mark:
                return LeaseError("lease_unknown" if s.get("state") != "gateway" else cause.code, cause.detail,
                                  restored=True if s.get("state") == "gateway" else None, state=s.get("state"))
            self.cancel(s["generation"])
            s = self.state()
        except LeaseError:
            return LeaseError("lease_unknown", cause.detail)
        return LeaseError(cause.code, cause.detail, restored=s.get("state") == "gateway", state=s.get("state"))

    def cancel(self, generation: int) -> None:
        status, data = self._call("POST", "/cancel", {"generation": generation})
        if status != 200:
            raise self._refusal(status, data)

    def resume(self, generation: int) -> None:
        """Give the cable back and make sure the gateway has it."""
        try:
            status, data = self._call("POST", "/resume", {"generation": generation})
        except LeaseError as e:
            status, data = 0, {"detail": e.detail, "error": e.code}
        try:
            s = self.state()
        except LeaseError as e:
            raise LeaseError("gateway_not_restored", e.detail) from e
        if status == 200 and s.get("state") == "gateway":
            return
        err = self._refusal(status, data) if status != 200 else LeaseError("gateway_not_restored", "")
        if s.get("generation") != generation:
            err = LeaseError("stale_lease", "another lease has replaced ours")
        err.state, err.restored = s.get("state"), s.get("state") == "gateway"
        raise err


def _pending_path(state_dir: str) -> str:
    return os.path.join(state_dir, "pending-lease.json")


def pending_lease(state_dir: str) -> dict | None:
    """A hand-over that was started and never finished (the program died, or the gateway could not be restored)."""
    try:
        with open(_pending_path(state_dir), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and isinstance(d.get("generation"), int) else None
    except (OSError, ValueError):
        return None


def _forget(state_dir: str) -> None:
    with contextlib.suppress(OSError):
        os.remove(_pending_path(state_dir))


def resume_pending(handover: GatewayHandover, state_dir: str) -> None:
    """Only on a person's request: what the dead program did to the radio is not known."""
    p = pending_lease(state_dir)
    if p is None:
        raise LeaseError("not_found", "no unfinished hand-over")
    s = handover.state()
    if s.get("generation") != p["generation"] or s.get("state") == "gateway":
        _forget(state_dir)
        raise LeaseError("stale_lease", "that lease is over", restored=s.get("state") == "gateway", state=s.get("state"))
    handover.resume(p["generation"])
    _forget(state_dir)


@contextlib.contextmanager
def gateway_port(handover: GatewayHandover, owner: str, purpose: str, *, state_dir: str,
                 expected_port: str | None = None, claim_within_s: float = 120.0, wait_s: float = 2.0):
    """Yield the held SerialLease (`.port` is the port to open, and no other). Open and close the port inside."""
    if pending_lease(state_dir):
        raise LeaseError("lease_pending", "finish the earlier hand-over first")
    s = handover.release(owner, purpose, claim_within_s=claim_within_s)
    gen, port, lock_dir = s["generation"], s["port"], s["lock_dir"]
    lease = SerialLease(port, purpose, run_dir=lock_dir, owner=owner, generation=gen, wait_s=wait_s)

    def give_up(code: str, detail: str):
        """We hold nothing and never did: cancel, which the gateway allows only if nobody used the port."""
        try:
            handover.cancel(gen)
            state = handover.state().get("state")
        except LeaseError:
            return LeaseError(code, detail)
        return LeaseError(code, detail, restored=state == "gateway", state=state)

    if expected_port and devlock.key_for(expected_port) != s["key"]:
        raise give_up("port_mismatch", f"the gateway's port is {port}")
    if lease.key != s["key"] or not (os.path.isdir(lock_dir) and os.access(lock_dir, os.W_OK)):
        # the gateway made that directory; if we cannot use it, we are not on its computer or not allowed to lock there
        raise give_up("lease_not_local", f"the gateway's lock directory {lock_dir} is not usable from here")
    now = handover.state()
    if now.get("generation") != gen or now.get("state") != "released":
        if now.get("generation") == gen and now.get("state") == "expired":
            raise give_up("lease_expired", "nobody took the cable in time")
        raise LeaseError("lease_unknown", f"the lease is now {now.get('state')}", state=now.get("state"))
    os.makedirs(state_dir, exist_ok=True)
    _write_json(_pending_path(state_dir), {"generation": gen, "owner": owner, "port": port, "purpose": s["purpose"]})
    try:
        lease.acquire()
    except LeaseError as e:
        _forget(state_dir)
        # somebody else took the released cable: their use is unknown to us, so neither cancel nor resume
        raise LeaseError("lease_busy", e.detail, restored=False, state="held") from e
    try:
        now = handover.state()
        if now.get("generation") != gen or now.get("state") not in ("released", "held"):
            raise LeaseError("lease_unknown", f"the lease is now {now.get('state')}", state=now.get("state"))
        lease.port = port
        yield lease
    except BaseException:
        lease.release()
        with contextlib.suppress(LeaseError):      # the first error is the one to report
            handover.resume(gen)
            _forget(state_dir)
        raise
    lease.release()
    handover.resume(gen)                            # a failure here is raised: the pending record stays
    _forget(state_dir)
