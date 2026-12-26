# SPDX-License-Identifier: MIT
"""Serial ownership (fp31.lease v1, SHARED_CONTRACTS C3 revision 2). The device lock is the truth; the port name is where
the cable is, never which radio is on it. The lock and its sidecar are the SDK's (:mod:`m17link.lease`).

Two modes, chosen by configuration before the job and never by what happens to answer:

* **direct** (:class:`LocalLease`): the lock alone. A computer without a vehicle gateway.
* **gateway-managed** (:class:`GatewayLease`): the running gateway hands the port over, and the lock is taken in the
  directories it names. Anything unclear ends the job before a port is opened. There is no fall-back to direct.

``acquire`` returns a :class:`Lease`. ``confirm()`` is asked again before the first write. ``release(resume)`` frees the
locks and says what became of the gateway: ``restored``, ``not_restored``, ``unknown`` or ``not_applicable``."""
import contextlib
import json
import os
import socket
import stat
import time
import urllib.error
import urllib.parse
import urllib.request

from m17link import devlock
from m17link.lease import hold_port

from . import layout
from .errors import UpdateError

OWNER = "updater"
RELEASE_TIMEOUT_S = 40.0        # the gateway confirms a radio stop and may wait for a packet before it answers
TIMEOUT_S = 10.0
CLAIM_WITHIN_S = 120
ADOPTABLE = ("released", "expired", "returned")     # a lease of ours that nobody holds
CONTRACT = 2                    # below this the gateway does not name every directory to lock (UPDATER_REVIEW S4-1)
CONFIRM_S = 10.0                # for the gateway to say "held, by you"
RESTORE_WAIT_S = 60.0           # for the radio to be the gateway's again after resume
KEPT_CODES = ("stop_unconfirmed", "tx_active", "port_busy", "lease_busy", "no_serial_radio", "stale_lease", "lease_used",
              "gateway_auth", "handover_unsupported")
PHASE10_LOCK_DIR = "/var/lib/m17link-gateway/run"       # where a Phase 10 gateway locks its serial port


def installed_dirs():
    """Directories another program on this computer locks in, whatever a gateway says about them."""
    return [PHASE10_LOCK_DIR] if os.name == "posix" else []


try:
    from m17link.portlock import known_dirs as direct_dirs  # the shared list, where the SDK has it (S4)
except ImportError:
    GATEWAY_LOCK_DIRS = ("/run/m17link", PHASE10_LOCK_DIR)

    def direct_dirs():
        """With no gateway managing the cable: every directory a program on this computer may lock in."""
        return list(GATEWAY_LOCK_DIRS) if os.name == "posix" else []


def _present(directory):
    """False only when the directory certainly does not exist: a broken link on the way to it is not "not there"."""
    try:
        os.stat(directory)
    except FileNotFoundError:
        p = os.path.abspath(directory)
        while not os.path.lexists(p) and os.path.dirname(p) != p:
            p = os.path.dirname(p)
        return os.path.islink(p)
    except OSError:
        pass
    return True


try:
    from m17link.portlock import present as _present       # the shared rule, where the SDK has it (S4)
except ImportError:
    pass


def _folders(required, optional=()):
    """The directories that must be locked, once each (C3 rule 3: one that cannot be locked counts as held, so none is
    ever left out because it cannot be looked into). ``required``: named by the gateway, must be there. ``optional``: known
    here, left out only when it certainly does not exist."""
    out, seen = [], set()
    for d, may_be_absent in [(d, False) for d in required] + [(d, True) for d in optional]:
        if os.path.realpath(d) in seen:
            continue
        try:
            mode = os.stat(d).st_mode
        except FileNotFoundError:
            if may_be_absent and not _present(d):
                continue
            raise UpdateError("lock_folder_unusable", f"{d}: it does not exist on this computer", retryable=True)
        except OSError as e:
            raise UpdateError("lock_folder_unusable", f"{d}: {type(e).__name__}: {e.strerror}", retryable=True)
        if not stat.S_ISDIR(mode):
            raise UpdateError("lock_folder_unusable", f"{d}: it is not a directory", retryable=True)
        seen.add(os.path.realpath(d))
        out.append(d)
    return out


class Lease:
    def __init__(self, port, release, confirm=None):
        self.port, self._release, self._confirm = port, release, confirm

    def confirm(self):
        """Raises unless the cable is still this process's."""
        if self._confirm:
            self._confirm()

    def release(self, resume=True):
        return self._release(resume)

    __call__ = release          # the shape the first client had; the coordinator's acceptance participants use it


class _Held:
    """The lock on the port in one or more directories, all or none, with the generation in each sidecar."""

    def __init__(self, port, purpose, dirs, generation=0):
        self.held = []
        for d in dirs:
            try:
                ctx = hold_port(port, OWNER, purpose, run_dir=d, generation=generation)
                ctx.__enter__()
            except devlock.DeviceBusy as e:
                self.drop()
                # S4's hold_port says "busy" for a folder it cannot lock too; only a holder is another program
                holder = type(e) is devlock.DeviceBusy or isinstance(e.__context__, devlock.DeviceBusy)
                raise UpdateError("port_busy" if holder else "lock_folder_unusable", str(e), retryable=True)
            except OSError as e:
                self.drop()
                raise UpdateError("lock_folder_unusable", f"{d}: {type(e).__name__}: {e.strerror or e}", retryable=True)
            self.held.append(ctx)

    def drop(self):
        while self.held:
            with contextlib.suppress(OSError):
                self.held.pop().__exit__(None, None, None)


class LocalLease:
    managed = False

    def __init__(self, run_dir=None, extra_dirs=None):
        self.run_dir = run_dir or devlock.default_run_dir()
        self.extra = None if extra_dirs is None else list(extra_dirs)

    def acquire(self, port, purpose):
        own = os.path.realpath(self.run_dir)                # its own directory, created when it is not there
        extra = direct_dirs() if self.extra is None else self.extra     # asked now: a gateway may have started since
        held = _Held(port, purpose, [self.run_dir] + [d for d in _folders((), extra) if os.path.realpath(d) != own])

        def release(_resume):
            held.drop()
            return "not_applicable"
        return Lease(port, release)

    def restore(self):
        return "not_applicable"

    def holds_gateway(self):
        return False


class GatewayError(Exception):
    """``definite``: the gateway did not do what was asked. Otherwise nobody knows whether it did."""

    def __init__(self, code, detail, definite, status=None):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail, self.definite, self.status = code, detail, definite, status


class GatewayClient:
    """The gateway's routes (S4). An administrator's bearer token; no CSRF with a bearer."""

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
        """One request below /api/v1 -> the JSON object, or a GatewayError that says whether anything may have happened."""
        req = urllib.request.Request(self.base + "/api/v1" + path,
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
                raise GatewayError("handover_unsupported", f"the gateway has no {path}", True, e.code)
            # a refusal (4xx) changed nothing; a failure inside the gateway (5xx) may have happened half way
            raise GatewayError(code or "gateway_error", detail or f"HTTP {e.code}", e.code < 500, e.code)
        except urllib.error.URLError as e:
            never_sent = isinstance(e.reason, (ConnectionRefusedError, socket.gaierror))
            raise GatewayError("gateway_unreachable", str(e.reason), never_sent)
        except (OSError, TimeoutError) as e:        # cut or timed out after the request may have arrived
            raise GatewayError("gateway_unreachable", f"{type(e).__name__}: {e}", False)
        except ValueError as e:
            raise GatewayError("gateway_bad_answer", f"not JSON: {e}", False)
        if not isinstance(out, dict):
            raise GatewayError("gateway_bad_answer", "not a JSON object", False)
        return out

    def _lease(self, method, path, body=None, timeout=TIMEOUT_S):
        out = self._ask(method, "/radio/lease" + path, body, timeout)
        if not (out.get("schema") == "fp31.lease" and out.get("version") == 1
                and isinstance(out.get("generation"), int) and isinstance(out.get("state"), str)):
            raise GatewayError("gateway_bad_answer", "not an fp31.lease v1 answer with a generation", False)
        return out

    def contract(self):
        """The fp31 contract revision the gateway implements, 0 when it does not say."""
        v = (self._ask("GET", "/features").get("contracts") or {}).get("fp31")
        return v if isinstance(v, int) else 0

    def radio(self):
        """-> (radio state, armed). ``armed`` is None when the gateway does not say."""
        r = self._ask("GET", "/status").get("radio") or {}
        return r.get("state"), (r.get("tx") or {}).get("armed")

    def state(self):
        return self._lease("GET", "")

    def release(self, purpose):
        return self._lease("POST", "/release", {"owner": OWNER, "purpose": purpose[:100], "claim_within_s": CLAIM_WITHIN_S,
                                                "resume_if_unclaimed": False}, timeout=RELEASE_TIMEOUT_S)

    def resume(self, generation):
        return self._lease("POST", "/resume", {"generation": generation})

    def cancel(self, generation):
        return self._lease("POST", "/cancel", {"generation": generation})


def _same_port(a, b):
    return bool(a and b) and os.path.realpath(a) == os.path.realpath(b)


def _grant(s):
    """What must be in an answer before the cable counts as given (C3 rules 2 and 3). -> the problem, or None."""
    for k in ("port", "key", "lock_dir"):
        if not (isinstance(s.get(k), str) and s[k]):
            return f"no {k}"
    if s["key"] != devlock.key_for(s["port"]):
        return f"the key {s['key']} is not that of {s['port']}"
    extra = s.get("extra_lock_dirs")
    if not (isinstance(extra, list) and all(isinstance(d, str) and d for d in extra)):
        return "no list of extra_lock_dirs"
    return None


class GatewayLease:
    managed = True

    def __init__(self, client, state_dir=None, extra_dirs=None, sleep=time.sleep):
        """``state_dir``: where a kept lease is noted, so that a restarted updater can take it up again. Without one
        nothing is noted and a kept lease is never adopted."""
        self.client, self.sleep = client, sleep
        self.extra = installed_dirs() if extra_dirs is None else list(extra_dirs)
        self.path = os.path.join(state_dir, "gateway-lease.json") if state_dir else ""

    def _record(self):
        try:
            with open(self.path, "rb") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _note(self, **rec):
        if not self.path:
            return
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
        try:                                        # both only read: the gateway, the token, the contract
            revision = self.client.contract()
            s = self.client.state()
        except GatewayError as e:
            raise UpdateError(e.code, f"{e.detail}; nothing was asked of the gateway", retryable=True)
        if revision < CONTRACT:
            raise UpdateError("gateway_too_old", f"the gateway implements fp31 contracts {revision}, the updater needs "
                              f"{CONTRACT}; nothing was asked of it")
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
        generation = s["generation"]
        self._note(generation=generation)
        problem = _grant(s)
        if problem or not _same_port(port, s.get("port")):
            self._refuse("gateway_bad_answer", problem or "another port", generation, adopted)
        port = s["port"]
        try:
            held = _Held(port, purpose, _folders([s["lock_dir"]] + s["extra_lock_dirs"], self.extra), generation)
        except UpdateError as e:
            self._refuse(e.code, e.detail, generation, adopted)

        def confirm():
            self._confirm(generation)

        def release(resume):
            held.drop()
            return self._resume(generation) if resume else "not_restored"
        try:
            confirm()
        except UpdateError as e:
            held.drop()
            self._refuse(e.code, e.detail, generation, adopted)
        return Lease(port, release, confirm)

    def _refuse(self, code, detail, generation, adopted):
        """The cable was handed over and cannot be used: nothing was opened. Give it back and say what became of it."""
        back = self._give_back(generation, adopted)
        error = UpdateError(code, f"{detail}; gateway: {back}", retryable=True)
        error.gateway = back
        raise error

    def _confirm(self, generation):
        """C3 rule 4: the gateway must see this process holding the port, under this generation."""
        end, last = time.monotonic() + CONFIRM_S, "no answer"
        while True:
            try:
                s = self.client.state()
                by = (s.get("held_by") or {}).get("pid")
                if s["generation"] == generation and s["state"] == "held" and by == os.getpid():
                    return
                last = f"state {s['state']}, generation {s['generation']}, held by pid {by}"
                if s["generation"] != generation or s["state"] in ("gateway", "resuming"):
                    break                           # waiting cannot make this ours again
            except GatewayError as e:
                last = f"{e.code}: {e.detail}"
                break
            if time.monotonic() > end:
                break
            self.sleep(0.2)
        raise UpdateError("handover_lost", last, retryable=True)

    def _release(self, before, purpose):
        """Ask for the cable. ``before``: the generation seen just now; ours will be the next one."""
        self._note(pending_after=before)            # written first: an answer that never arrives is still recognised
        try:
            s = self.client.release(purpose)
            if s["state"] != "released" or s["generation"] <= before or s.get("owner") != OWNER:
                raise GatewayError("gateway_bad_answer", f"release answered {s['state']} generation {s['generation']}", False)
            return s
        except GatewayError as e:
            if e.definite:                          # the gateway's own code reaches the operator where there is one
                self._forget()
                raise UpdateError(e.code if e.code in KEPT_CODES else "handover_refused", f"{e.code}: {e.detail}",
                                  retryable=True)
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
        return "not_restored" if adopted else self._resume(generation)

    # ---- giving it back -------------------------------------------------------------------------------
    def _resume(self, generation):
        """C7 "gateway restored": resume accepted with this generation, and then the gateway says it has the radio."""
        for attempt in range(3):
            try:
                if self.client.resume(generation)["generation"] == generation:
                    break
            except GatewayError as e:
                try:                                # did it happen all the same?
                    s = self.client.state()
                except GatewayError:
                    s = None
                if s and s["generation"] != generation:
                    return "not_restored"           # another lease since: not ours to end
                if s and s["state"] == "gateway":
                    break
                if e.status in (401, 403) or attempt == 2:
                    return "not_restored" if e.definite else "unknown"
            self.sleep(2.0)
        else:
            return "unknown"
        end, answered = time.monotonic() + RESTORE_WAIT_S, False
        while True:
            try:
                s = self.client.state()
                radio, armed = self.client.radio()
                answered = True
                if s["generation"] != generation:
                    return "not_restored"
                if s["state"] == "gateway" and radio in ("connected", "rx") and armed is False:
                    self._forget()
                    return "restored"
            except GatewayError:
                answered = False
            if time.monotonic() > end:
                if answered and s["state"] == "gateway":
                    self._forget()                  # the lease is over; the radio is just not there
                return "not_restored" if answered else "unknown"
            self.sleep(0.5)

    def restore(self):
        """The operator gives the cable back after a job that kept it. Only a lease of the updater's."""
        try:
            s = self.client.state()
            if s["state"] == "gateway":             # the lease is over: restored only if the radio is really there
                radio, armed = self.client.radio()
                self._forget()
                return "restored" if radio in ("connected", "rx") and armed is False else "not_restored"
        except GatewayError:
            return "unknown"
        rec = self._record()
        ours = s["generation"] == rec.get("generation") or s["generation"] == rec.get("pending_after", -2) + 1
        # "held" may be a poll old (the holder just left); the gateway looks again and refuses while somebody has the lock
        if not ours or s.get("owner") != OWNER or s["state"] not in ADOPTABLE + ("held",):
            return "not_restored"
        return self._resume(s["generation"])
