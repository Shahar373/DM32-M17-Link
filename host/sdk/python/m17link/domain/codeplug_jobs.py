# SPDX-License-Identifier: MIT
"""Reading in the background with progress, and the verified snapshot files. One read per radio at a time, under the
same exclusive lock as every other use of the radio. A read that fails saves nothing."""
from __future__ import annotations

import os
import re
import threading
import uuid

from . import codeplug_sim as sim
from . import he
from .codeplug_snapshot import Snapshot, read_snapshot
from .codeplug_wire import ReadError
from .lease import LeaseError
from .revision import _atomic, safe_id

SUFFIX = ".m17cp.json"
_NAME = re.compile(r"^\d{8}T\d{6}Z-[0-9a-f]{6}\.m17cp\.json$")


def demo_devices(targets: dict) -> dict:
    """SYNTHETIC memory per radio; B has the older zone records, so both formats are seen."""
    return {t: sim.SimulatedCodeplugDevice(sim.demo_memory(v["callsign"], legacy_zones=t == "b", variant=t))
            for t, v in targets.items()}


class CodeplugReads:
    def __init__(self, root: str, devices: dict, lease_for):
        self.root, self.devices, self.lease_for = root, devices, lease_for
        self._mutex = threading.Lock()
        self._jobs: dict[str, dict] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._cancel: dict[str, threading.Event] = {}

    def simulated(self, t: str) -> bool:
        return bool(getattr(self.devices.get(t), "simulated", False))

    def _dir(self, t: str) -> str:
        d = os.path.join(self.root, safe_id(t))
        os.makedirs(d, exist_ok=True)
        return d

    def _set(self, t: str, **kw) -> None:
        with self._mutex:
            self._jobs[t] = {**self._jobs.get(t, {}), **kw}

    def start(self, t: str) -> dict:
        device = self.devices.get(t)
        if device is None:
            raise ReadError("read_not_validated")
        with self._mutex:
            if self._jobs.get(t, {}).get("state") == "running":
                raise ReadError("read_running")
            self._jobs[t] = {"state": "running", "step": "discover", "done": 0, "total": 0, "code": None,
                             "message_he": None, "snapshot": None}
            self._cancel[t] = threading.Event()
        worker = threading.Thread(target=self._run, args=(t, device), daemon=True)
        self._threads[t] = worker
        worker.start()
        return self.status(t)

    def _run(self, t: str, device) -> None:
        def fail(code):
            self._set(t, state="failed", code=code, message_he=he.message(code))
        try:
            with self.lease_for(t):
                snap, stats = read_snapshot(device, device={"target": t, "simulated": self.simulated(t)},
                                            progress=lambda step, done, total: self._set(t, step=step, done=done, total=total),
                                            cancel=self._cancel[t].is_set)
                name = self.save(t, snap)
            self._set(t, state="done", step="saved", snapshot=name, requests=stats["requests"],
                      wire_bytes=stats["wire_bytes"], info=stats["info"])
        except (ReadError, LeaseError) as e:
            fail(e.code)
        except OSError:
            fail("device_unreachable")
        except Exception:                      # noqa: BLE001 - a job never stays "running"
            fail("internal")
            raise

    def wait(self, t: str, timeout: float = 30.0) -> dict:
        if t in self._threads:
            self._threads[t].join(timeout)
        return self.status(t)

    def cancel(self, t: str) -> dict:
        if t in self._cancel:
            self._cancel[t].set()
        return self.status(t)

    def save(self, t: str, snap: Snapshot) -> str:
        """Written, read back and verified; a file that does not verify is removed and reported."""
        name = f"{snap.created.replace(':', '').replace('-', '')}-{uuid.uuid4().hex[:6]}{SUFFIX}"
        path = os.path.join(self._dir(t), name)
        _atomic(path, snap.to_json())
        try:
            if self.load(t, name).sha256 != snap.sha256:
                raise ReadError("backup_corrupt")
        except ReadError:
            os.unlink(path)
            raise
        return name

    def load(self, t: str, name: str) -> Snapshot:
        if not isinstance(name, str) or not _NAME.match(name):
            raise ReadError("id_invalid")
        try:
            with open(os.path.join(self._dir(t), name), encoding="utf-8") as f:
                return Snapshot.from_json(f.read())
        except FileNotFoundError:
            raise ReadError("not_found") from None
        except UnicodeDecodeError as e:
            raise ReadError("backup_corrupt") from e

    def snapshots(self, t: str) -> list[dict]:
        out = []
        for name in sorted((n for n in os.listdir(self._dir(t)) if _NAME.match(n)), reverse=True):
            try:
                s = self.load(t, name)
                out.append({"id": name, "ok": True, "created": s.created, "digest": s.config["digest"],
                            "channels": len(s.config["channels"])})
            except (ReadError, OSError):
                out.append({"id": name, "ok": False})
        return out

    def status(self, t: str) -> dict:
        with self._mutex:
            job = dict(self._jobs.get(t) or {"state": "idle"})
        available = t in self.devices
        return {"available": available, "reason": None if available else "read_not_validated",
                "simulated": self.simulated(t), "job": job, "snapshots": self.snapshots(t)}
