# SPDX-License-Identifier: MIT
"""Contract C3 from the CPS side: take the port's `devlock` before anything, describe the holder in the sidecar,
never steal. A running gateway is asked to hand over; its refusal is final. The gateway endpoints are Session 4's
and were not available when this was written: the hand-over is tested against a fake of the contract only."""
from __future__ import annotations

import datetime
import json
import os

from .. import devlock


class LeaseError(RuntimeError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code, self.detail = code, detail


class SerialLease:
    def __init__(self, port: str, purpose: str, *, run_dir: str | None = None, extra_dirs: tuple = (),
                 owner: str = "cps"):
        self.key = devlock.key_for(port)
        self.dirs = [run_dir or devlock.default_run_dir(), *extra_dirs]
        self.purpose, self.owner = purpose, owner
        self._locks: list[devlock.DeviceLock] = []

    @property
    def held(self) -> bool:
        return bool(self._locks)

    def _sidecar(self, d: str) -> str:
        return os.path.join(d, f"m17link-{self.key}.lease.json")

    def acquire(self) -> "SerialLease":
        try:
            for d in self.dirs:
                self._locks.append(devlock.DeviceLock(d, self.key, self.owner).acquire())
        except (devlock.DeviceBusy, OSError) as e:
            self.release()
            raise LeaseError("lease_busy", str(e)) from e
        for d in self.dirs:
            generation = 0
            try:
                with open(self._sidecar(d), encoding="utf-8") as f:
                    generation = int(json.load(f).get("generation", 0))
            except (OSError, ValueError, TypeError, AttributeError):
                pass
            info = {"schema": "fp31.lease", "version": 1, "key": self.key, "owner": self.owner, "pid": os.getpid(),
                    "since": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "purpose": self.purpose, "yieldable": False, "generation": generation + 1}
            with open(self._sidecar(d), "w", encoding="utf-8") as f:
                json.dump(info, f)
        return self

    def release(self) -> None:
        while self._locks:
            self._locks.pop().release()

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()


class GatewayHandover:
    """`post(path, body) -> (status, json)` carries the caller's authentication (admin + CSRF or Bearer)."""

    def __init__(self, post):
        self.post = post

    def release(self, purpose: str) -> int:
        try:
            status, body = self.post("/api/v1/radio/lease/release", {"purpose": purpose})
        except OSError as e:
            raise LeaseError("device_unreachable", str(e)) from e
        if status != 200 or not isinstance(body, dict) or not isinstance(body.get("generation"), int):
            raise LeaseError("lease_refused", f"HTTP {status}")
        return body["generation"]

    def resume(self) -> None:
        status, _ = self.post("/api/v1/radio/lease/resume", {})
        if status != 200:
            raise LeaseError("lease_refused", f"HTTP {status}")
