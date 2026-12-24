# SPDX-License-Identifier: MIT
"""Serial ownership (fp31.lease v1, SHARED_CONTRACTS C3). The device lock is the truth; the port name is where the cable
is, never which radio is on it.

Two modes, chosen by configuration and never by what happens to answer:

* **standalone** (:class:`LocalLease`): the lock alone. Windows, or a Pi with no vehicle gateway.
* **gateway-managed** (:class:`GatewayLease`): the running gateway must hand the port over and say so. Anything unclear
  refuses the job. There is no fall-back to standalone.

``acquire`` returns a :class:`Lease`. ``Lease.release(resume)`` frees the lock and, in managed mode, says what became of
the gateway: ``restored``, ``held`` (kept off the radio on purpose), ``failed`` or ``unknown``."""
import contextlib
import json
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

from m17link import devlock

from . import layout
from .errors import UpdateError

OWNER = "updater"
RELEASE_TIMEOUT_S = 40.0        # the gateway confirms a radio stop and may wait for a packet before it answers
TIMEOUT_S = 10.0
CLAIM_WITHIN_S = 120
ADOPTABLE = ("released", "expired", "returned")     # a lease of ours that nobody holds


@contextlib.contextmanager
def _own_hold(port, purpose, run_dir, generation, wait_s):
    """What ``m17link.lease.hold_port`` does, for an SDK that does not have it yet (before S4 is merged)."""
    key = devlock.key_for(port)
    lock = devlock.DeviceLock(run_dir, key, "m17link-" + OWNER).acquire(wait_s=wait_s)
    side = os.path.join(run_dir, f"m17link-{key}.lease.json")
    try:
        info = {"schema": "fp31.lease", "version": 1, "key": key, "owner": OWNER, "pid": os.getpid(),
                "since": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "purpose": purpose[:100],
                "yieldable": False, "generation": generation}
        with contextlib.suppress(OSError):          # information only; the lock is the truth
            layout.write_atomic(side, json.dumps(info).encode("utf-8"))
        yield lock
    finally:
        with contextlib.suppress(OSError):
            os.remove(side)
        lock.release()


def hold(port, purpose, run_dir, generation=0, wait_s=2.0):
    """The shared helper of the SDK when it is there. ``wait_s`` covers a gateway looking at the lock."""
    try:
        from m17link import lease as sdk
    except ImportError:
        return _own_hold(port, purpose, run_dir, generation, wait_s)
    return sdk.hold_port(port, OWNER, purpose, run_dir=run_dir, generation=generation, wait_s=wait_s)


class Lease:
    def __init__(self, port, release):
        self.port, self._release = port, release

    def release(self, resume=True):
        return self._release(resume)


class _Held:
    """Locks on the port in one or more directories, all or none."""

    def __init__(self, port, purpose, dirs, generation=0):
        self.held = []
        try:
            for d in dirs:
                ctx = hold(port, purpose, d, generation)
                ctx.__enter__()
                self.held.append(ctx)
        except (devlock.DeviceBusy, OSError) as e:
            self.drop()
            raise UpdateError("port_busy", str(e), retryable=True)

    def drop(self):
        while self.held:
            self.held.pop().__exit__(None, None, None)


class LocalLease:
    managed = False

    def __init__(self, run_dir=None, extra_dirs=()):
        self.run_dir, self.extra = run_dir or devlock.default_run_dir(), list(extra_dirs)

    def acquire(self, port, purpose):
        held = _Held(port, purpose, [self.run_dir] + self.extra)

        def release(_resume):
            held.drop()
            return "not_managed"
        return Lease(port, release)

    def restore(self):
        return "not_managed"

    def holds_gateway(self):
        return False


class GatewayError(Exception):
    """``definite``: the gateway did not do what was asked. Otherwise nobody knows whether it did."""

    def __init__(self, code, detail, definite, status=None):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail, self.definite, self.status = code, detail, definite, status


class GatewayClient:
    """The gateway's lease routes (S4, ``api/routers/lease.py``). An administrator's bearer token; no CSRF with a bearer."""

    def __init__(self, base_url, token, opener=None):
        u = urllib.parse.urlsplit(base_url)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise UpdateError("bad_request", "the gateway address must be http(s)://host[:port]")
        if u.scheme == "http" and u.hostname not in ("127.0.0.1", "localhost", "::1"):
            raise UpdateError("bad_request", "the token is sent in clear only to this machine: use https")
        if not token:
            raise UpdateError("bad_request", "no gateway token")
        self.base, self.token = base_url.rstrip("/"), token
        # never through an HTTP proxy from the environment: the token and the radio stay on this machine
        self.opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({})).open

    def _ask(self, method, path, body=None, timeout=TIMEOUT_S):
        req = urllib.request.Request(self.base + "/api/v1/radio/lease" + path,
                                     None if body is None else json.dumps(body).encode("utf-8"),
                                     {"Content-Type": "application/json", "Authorization": "Bearer " + self.token}, method=method)
        try:
            with self.opener(req, timeout=timeout) as r:
                out = json.load(r)
        except urllib.error.HTTPError as e:
            try:
                said = json.loads(e.read())
                code, detail = str(said.get("error", "")), str(said.get("detail", ""))
            except (ValueError, AttributeError, OSError):
                code, detail = "", ""
            if e.code in (401, 403):
                raise GatewayError("gateway_auth", f"HTTP {e.code} {code}", True, e.code)
            if e.code == 404:
                raise GatewayError("handover_unsupported", "this gateway has no lease API", True, e.code)
            # a refusal (4xx) changed nothing; a failure inside the gateway (5xx) may have happened half way
            raise GatewayError(code or "gateway_error", detail or f"HTTP {e.code}", e.code < 500, e.code)
        except urllib.error.URLError as e:
            never_sent = isinstance(e.reason, (ConnectionRefusedError, socket.gaierror))
            raise GatewayError("gateway_unreachable", str(e.reason), never_sent)
        except (OSError, TimeoutError) as e:        # cut or timed out after the request may have arrived
            raise GatewayError("gateway_unreachable", f"{type(e).__name__}: {e}", False)
        except ValueError as e:
            raise GatewayError("gateway_bad_answer", f"not JSON: {e}", False)
        if not (isinstance(out, dict) and out.get("schema") == "fp31.lease" and out.get("version") == 1
                and isinstance(out.get("generation"), int) and isinstance(out.get("state"), str)):
            raise GatewayError("gateway_bad_answer", "not an fp31.lease v1 answer with a generation", False)
        return out

    def state(self):
        return self._ask("GET", "")

    def release(self, purpose):
        return self._ask("POST", "/release", {"owner": OWNER, "purpose": purpose[:100], "claim_within_s": CLAIM_WITHIN_S,
                                              "resume_if_unclaimed": False}, timeout=RELEASE_TIMEOUT_S)

    def resume(self, generation):
        return self._ask("POST", "/resume", {"generation": generation})

    def cancel(self, generation):
        return self._ask("POST", "/cancel", {"generation": generation})


def _same_port(a, b):
    return bool(a and b) and os.path.realpath(a) == os.path.realpath(b)


class GatewayLease:
    managed = True

    def __init__(self, client, state_dir, extra_dirs=(), sleep=time.sleep):
        self.client, self.extra, self.sleep = client, list(extra_dirs), sleep
        self.path = os.path.join(state_dir, "gateway-lease.json")     # which lease is ours, across our own restarts

    # ---- our record -----------------------------------------------------------------------------------
    def _record(self):
        try:
            with open(self.path, "rb") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _note(self, **rec):
        layout.write_atomic(self.path, json.dumps(rec).encode("utf-8"))

    def _forget(self):
        with contextlib.suppress(OSError):
            os.remove(self.path)

    def holds_gateway(self):
        return os.path.isfile(self.path)

    def _ours(self, s):
        """A lease the updater took and did not give back: by generation, or the one whose answer was lost."""
        rec = self._record()
        return (s["state"] in ADOPTABLE and s.get("owner") == OWNER
                and (s["generation"] == rec.get("generation") or s["generation"] == rec.get("pending_after", -2) + 1))

    # ---- taking the cable -----------------------------------------------------------------------------
    def acquire(self, port, purpose):
        try:
            s = self.client.state()                 # read only: proves the gateway, the token and the contract
        except GatewayError as e:
            raise UpdateError(e.code, f"{e.detail}; nothing was asked of the gateway", retryable=True)
        if not s.get("available"):
            raise UpdateError("handover_unavailable", f"the gateway has no serial radio to hand over: {s.get('why_not')}")
        if not _same_port(port, s.get("port")):
            raise UpdateError("port_mismatch", f"the updater is set to {port}, the gateway's radio is on {s.get('port')}")
        adopted = False
        if s["state"] == "gateway":
            s = self._release(s["generation"], purpose)
        elif self._ours(s):
            adopted = True
        else:
            raise UpdateError("lease_busy", f"the cable is not the gateway's: {s['state']}, for {s.get('owner')} "
                              f"(generation {s['generation']})", retryable=True)
        generation, port, lock_dir = s["generation"], s.get("port"), s.get("lock_dir")
        self._note(generation=generation, port=port)
        if not port or not lock_dir:
            self._give_back(generation, adopted)
            raise UpdateError("gateway_bad_answer", "the gateway named no port or lock directory")
        try:
            held = _Held(port, purpose, [lock_dir] + [d for d in self.extra if d != lock_dir], generation)
        except UpdateError as e:
            back = self._give_back(generation, adopted)
            raise UpdateError("port_busy", f"{e.detail}; gateway: {back}", retryable=True)
        try:                                        # the lock is ours; is the lease still the one we were given?
            now = self.client.state()
            if now["generation"] != generation or now["state"] not in ("released", "held", "returned", "expired"):
                raise GatewayError("handover_lost", f"the lease is now {now['state']}, generation {now['generation']}", True)
        except GatewayError as e:
            held.drop()
            back = self._give_back(generation, adopted)
            raise UpdateError("handover_lost", f"{e.detail}; gateway: {back}", retryable=True)

        def release(resume):
            held.drop()
            return self._resume(generation) if resume else "held"
        return Lease(port, release)

    def _release(self, before, purpose):
        """Ask for the cable. ``before``: the generation seen just now; ours will be the next one."""
        self._note(pending_after=before)            # written first: an answer that never arrives is still recognised
        try:
            s = self.client.release(purpose)
            if s["state"] != "released" or s["generation"] <= before or s.get("owner") != OWNER:
                raise GatewayError("gateway_bad_answer", f"release answered {s['state']} generation {s['generation']}", False)
            return s
        except GatewayError as e:
            if e.definite:
                self._forget()
                raise UpdateError("handover_refused" if e.status == 409 else e.code, f"{e.code}: {e.detail}", retryable=True)
            raise UpdateError("handover_uncertain", f"{e.code}: {e.detail}; {self._reconcile(before)}", retryable=True)

    def _reconcile(self, before):
        """The answer to a release was lost. Nothing has been written, so undo what can be undone and say what is left."""
        for _ in range(3):
            try:
                s = self.client.state()
                if s["state"] == "gateway":
                    self._forget()
                    return "the gateway has the cable"
                if s.get("owner") == OWNER and s["generation"] == before + 1:
                    if self.client.cancel(s["generation"])["state"] == "gateway":
                        self._forget()
                        return "the hand-over was cancelled, the gateway has the cable"
                else:
                    return f"the cable is now {s['state']} for {s.get('owner')}"
            except GatewayError:
                pass
            self.sleep(1.0)
        return "whether the gateway released the cable is not known"

    def _give_back(self, generation, adopted):
        """After a failed claim. A lease taken over from an earlier job may cover a half written radio: never resumed."""
        return "held" if adopted else self._resume(generation)

    # ---- giving it back -------------------------------------------------------------------------------
    def _resume(self, generation):
        outcome = "unknown"
        for attempt in range(3):
            try:
                if self.client.resume(generation)["state"] == "gateway":
                    self._forget()
                    return "restored"
                outcome = "unknown"
            except GatewayError as e:
                outcome = "failed" if e.definite else "unknown"
                try:                                # did it happen all the same?
                    s = self.client.state()
                    if s["state"] == "gateway":
                        self._forget()
                        return "restored"
                    if s["generation"] != generation:
                        return "failed"             # another lease since: not ours to end
                except GatewayError:
                    pass
                if e.status in (401, 403):
                    break
            if attempt < 2:
                self.sleep(2.0)
        return outcome

    def restore(self):
        """The operator says the radio is on and normal: give the cable back. Only a lease of the updater's."""
        try:
            s = self.client.state()
        except GatewayError:
            return "unknown"
        if s["state"] == "gateway":
            self._forget()
            return "restored"
        # "held" may be a poll old (the holder just left); the gateway looks again and refuses while somebody has the lock
        if s.get("owner") != OWNER or s["state"] not in ADOPTABLE + ("held",):
            return "failed"
        return self._resume(s["generation"])
