# SPDX-License-Identifier: MIT
"""Serial ownership (fp31.lease): the existing devlock, plus the hand-over to and from a gateway. A held port is never
taken. The port name is where the cable is, never which radio is on it."""
import json
import os
import time
import urllib.error
import urllib.request

from m17link import devlock

from . import layout
from .errors import UpdateError


class LocalLease:
    def __init__(self, run_dir=None, extra_dirs=()):
        self.run_dir, self.extra = run_dir or devlock.default_run_dir(), list(extra_dirs)

    def acquire(self, port, purpose):
        key = devlock.key_for(port)
        held = []
        try:
            for d in [self.run_dir] + self.extra:
                held.append(devlock.DeviceLock(d, key, "updater").acquire())
        except (devlock.DeviceBusy, OSError) as e:
            for h in held:
                h.release()
            raise UpdateError("port_busy", str(e), retryable=True)
        side = os.path.join(self.run_dir, f"m17link-{key}.lease.json")
        info = {"schema": "fp31.lease", "version": 1, "key": key, "owner": "updater", "pid": os.getpid(),
                "since": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "purpose": purpose, "yieldable": False}
        try:
            layout.write_atomic(side, json.dumps(info).encode("utf-8"))
        except OSError:
            pass                                    # information only; the lock is the truth

        def release(resume=True):
            try:
                os.remove(side)
            except OSError:
                pass
            for h in held:
                h.release()
        return release


class GatewayClient:
    """POST /api/v1/radio/lease/release and /resume (contract C3). The gateway side is S4's; until it exists, this
    reports that there is no hand-over and the operator stops the gateway service."""

    def __init__(self, base_url, token, opener=urllib.request.urlopen):
        self.base, self.token, self.opener = base_url.rstrip("/"), token, opener

    def _post(self, path, body):
        req = urllib.request.Request(self.base + path, json.dumps(body).encode("utf-8"),
                                     {"Content-Type": "application/json", "Authorization": "Bearer " + self.token})
        with self.opener(req, timeout=15) as r:
            return json.load(r)

    def release(self, purpose):
        return self._post("/api/v1/radio/lease/release", {"purpose": purpose})

    def resume(self, generation):
        return self._post("/api/v1/radio/lease/resume", {"generation": generation})


class GatewayLease:
    def __init__(self, client, local=None):
        self.client, self.local = client, local or LocalLease()

    def acquire(self, port, purpose):
        generation = None
        try:
            generation = self.client.release(purpose).get("generation")
        except urllib.error.HTTPError as e:
            code = "handover_unsupported" if e.code == 404 else "handover_refused"
            raise UpdateError(code, f"the gateway answered {e.code}: it keeps the port (is the radio stop unconfirmed?)")
        except (urllib.error.URLError, ConnectionError):
            pass                                    # no gateway is running: the lock alone decides
        except (OSError, ValueError) as e:
            raise UpdateError("handover_refused", f"no clear answer from the gateway: {e}")
        unlock = self.local.acquire(port, purpose)

        def release(resume=True):
            unlock()
            if resume and generation is not None:   # after a doubtful write the gateway stays off the radio
                try:
                    self.client.resume(generation)
                except (OSError, ValueError):
                    pass                            # the gateway keeps waiting; that is the safe side
        return release
