# SPDX-License-Identifier: MIT
"""Contract C3 (`fp31.lease` v1), revision 2 of fp31-contracts, from the CPS and Studio side.

`SerialLease` is direct mode: a computer without a gateway. It takes the port in every lock directory that applies
on this computer, or in none, with Session 4's lock and sidecar code (`m17link.devlock`, `m17link.lease`).

`gateway_port` is gateway-managed mode. It never turns into direct mode:

    require contracts.fp31 >= 2
    release(owner, purpose) -> generation, port, key, lock_dir, extra_lock_dirs
    lock in exactly those directories, then confirm `held`, our generation, `held_by` this process
    use the port; confirm again before a first write (`begin_write`)
    unlock, resume(generation), check that the gateway has the port again

Anything uncertain ends the job before a port is opened. After `begin_write` without `write_verified` the gateway is
not resumed. After a crash, `pending_lease` and `resume_pending` let a person finish the job."""
from __future__ import annotations

import contextlib
import datetime
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from .. import devlock, lease as sdk
from ..ports import normalize

OWNERS = ("updater", "cps", "studio", "diagnostics", "manual")
PREFIX = "/api/v1/radio/lease"
CONTRACT_NEEDED = 2
CONFIRM_S = 10.0
# Lock directories other M17Link programs use on the same computer. `devlock.default_run_dir()` of a user who cannot
# write /run is a temporary folder, while the gateway service locks in /run/m17link and Phase 10 in its own.
KNOWN_LOCK_DIRS = ("/run/m17link", "/var/lib/m17link-gateway/run")


def canonical_port(port: str) -> str:
    """One spelling per port, so one lock: `\\\\.\\com5` and `COM5` are the same cable."""
    p = str(port).strip()
    if p.startswith("\\\\.\\"):
        p = p[4:]
    return normalize(p)


def _may_exist(path: str) -> bool:
    """False only when the folder certainly does not exist. Anything else that stops us from looking means a program
    with more rights may be holding the port there: that is "busy, cannot check", never "not installed"."""
    try:
        os.stat(path)
        return True                                        # not a folder: locking in it fails, which is also busy
    except FileNotFoundError:
        if os.path.lexists(path):                          # a link that leads nowhere: something is meant to be there
            raise LeaseError("lease_busy", f"cannot check the lock folder {path}: broken link") from None
        parent = os.path.dirname(path)
        while parent != os.path.dirname(parent) and not os.path.lexists(parent):
            parent = os.path.dirname(parent)
        if os.access(parent, os.R_OK | os.X_OK):
            return False
        raise LeaseError("lease_busy", f"cannot check the lock folder {path}") from None
    except OSError as e:
        raise LeaseError("lease_busy", f"cannot check the lock folder {path}: {e.strerror or e}") from e


def lock_dirs(run_dir: str | None = None, extra_dirs: tuple = ()) -> list[str]:
    """The directories to lock in. Without `run_dir`: the default one and every known one that may exist.
    `extra_dirs` (the ones a gateway names) are always required."""
    found = [run_dir] if run_dir else [devlock.default_run_dir(), *(d for d in KNOWN_LOCK_DIRS if _may_exist(d))]
    out: dict[str, str] = {}
    for d in [*found, *extra_dirs]:
        out.setdefault(os.path.realpath(d), d)            # two locks on one file would block ourselves
    return list(out.values())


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
        self.port = canonical_port(port)
        self.key = devlock.key_for(self.port)
        self.dirs = lock_dirs(run_dir, extra_dirs)
        self.writing = False
        self.purpose, self.owner, self.generation, self.wait_s = str(purpose)[:100], owner, int(generation), wait_s
        self._locks: list[devlock.DeviceLock] = []

    @property
    def held(self) -> bool:
        return bool(self._locks)

    def acquire(self) -> "SerialLease":
        try:
            for d in self.dirs:
                self._locks.append(devlock.DeviceLock(d, self.key, f"m17link-{self.owner}").acquire(wait_s=self.wait_s))
        except (devlock.DeviceBusy, OSError) as e:        # a directory we cannot lock in counts as held
            self.release()
            raise LeaseError("lease_busy", str(e)) from e
        for d in self.dirs:
            sdk.write_sidecar(d, self.key, self.owner, self.purpose, generation=self.generation)
        return self

    def release(self) -> None:
        for d in self.dirs[:len(self._locks)]:
            sdk.remove_sidecar(d, self.key)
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

    def require_revision(self) -> None:
        """Rule 2 of C3: a gateway below contract 2 never gives the cable. Nothing has been asked of it yet."""
        status, data = self._call("GET", "/api/v1/features", prefix="")
        if status != 200:
            raise self._refusal(status, data)
        contracts = data.get("contracts")
        level = contracts.get("fp31") if isinstance(contracts, dict) else None
        if not isinstance(level, int) or level < CONTRACT_NEEDED:
            raise LeaseError("gateway_too_old", f"the gateway has contracts.fp31 = {level}, {CONTRACT_NEEDED} is needed",
                             restored=True, state="gateway")

    def _call(self, method: str, path: str, body: dict | None = None, *, prefix: str = PREFIX):
        try:
            status, data = self.request(method, prefix + path, body)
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
        self.require_revision()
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
                and data.get("purpose") == mark and data.get("port") and data.get("lock_dir") and data.get("key")
                and isinstance(data.get("extra_lock_dirs"), list)
                and all(isinstance(d, str) and d for d in data["extra_lock_dirs"])):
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


class ManagedLease(SerialLease):
    """The lease under a gateway. `port` is the port to open, and no other."""

    def __init__(self, handover: GatewayHandover, snapshot: dict, owner: str, purpose: str, *, wait_s: float,
                 confirm_s: float = CONFIRM_S):
        super().__init__(snapshot["port"], purpose, run_dir=snapshot["lock_dir"], owner=owner,
                         extra_dirs=tuple(snapshot["extra_lock_dirs"]), generation=snapshot["generation"], wait_s=wait_s)
        self.port, self.handover, self.confirm_s = snapshot["port"], handover, confirm_s

    def confirm(self) -> None:
        """The gateway must say: held, our generation, by this process."""
        end = time.monotonic() + self.confirm_s
        while True:
            s = self.handover.state()
            by = s.get("held_by") or {}
            if s.get("generation") != self.generation:
                raise LeaseError("lease_unknown", "another lease has replaced ours", state=s.get("state"))
            if s.get("state") == "held" and by.get("pid") == os.getpid() and by.get("owner") == f"m17link-{self.owner}":
                return
            if s.get("state") not in ("released", "held") or time.monotonic() >= end:
                raise LeaseError("lease_unknown", f"the gateway does not see our lock ({s.get('state')})",
                                 state=s.get("state"))
            time.sleep(0.1)

    def begin_write(self) -> None:
        """Call before the first byte that changes the radio. From here a lost gateway does not stop the job."""
        self.confirm()
        self.writing = True

    def write_verified(self) -> None:
        """Call only after the written data was read back and matched."""
        self.writing = False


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
                 expected_port: str | None = None, claim_within_s: float = 120.0, wait_s: float = 2.0,
                 confirm_s: float = CONFIRM_S):
    """Yield the held ManagedLease. Open and close the port inside."""
    if pending_lease(state_dir):
        raise LeaseError("lease_pending", "finish the earlier hand-over first")
    s = handover.release(owner, purpose, claim_within_s=claim_within_s)
    gen, port, lock_dir = s["generation"], s["port"], s["lock_dir"]
    lease = ManagedLease(handover, s, owner, purpose, wait_s=wait_s, confirm_s=confirm_s)

    def give_up(code: str, detail: str):
        """We hold nothing and never did: cancel, which the gateway allows only if nobody used the port."""
        try:
            handover.cancel(gen)
            state = handover.state().get("state")
        except LeaseError:
            return LeaseError(code, detail)
        return LeaseError(code, detail, restored=state == "gateway", state=state)

    if expected_port and devlock.key_for(canonical_port(expected_port)) != s["key"]:
        raise give_up("port_mismatch", f"the gateway's port is {port}")
    if lease.key != s["key"] or not all(os.path.isdir(d) and os.access(d, os.W_OK) for d in lease.dirs):
        # the gateway made that directory; if we cannot use it, we are not on its computer or not allowed to lock there
        raise give_up("lease_not_local", f"a lock directory of the gateway is not usable from here ({', '.join(lease.dirs)})")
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
        lease.confirm()
        yield lease
    except BaseException:
        writing = lease.writing
        lease.release()
        if not writing:                                   # after a doubtful write the gateway stays off the radio
            with contextlib.suppress(LeaseError):         # the first error is the one to report
                handover.resume(gen)
                _forget(state_dir)
        raise
    writing = lease.writing
    lease.release()
    if writing:
        raise LeaseError("recovery_required", "the write was not verified", restored=False)
    handover.resume(gen)                                  # a failure here is raised: the pending record stays
    _forget(state_dir)
