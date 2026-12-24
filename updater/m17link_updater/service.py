# SPDX-License-Identifier: MIT
"""The controller under both UIs: one job at a time, in its own thread. Also the second confirmation (C15): a job that
writes names the radio and the digest."""
import json
import os
import threading

from . import library, releases, device as device_mod
from . import texts_he as he
from . import view
from .engine import WRITES, Engine
from .errors import UpdateError
from .journal import Journal
from .store import Store
from .tool import FlashTool


def default_data_dir():
    if os.environ.get("M17LINK_UPDATER_DATA"):
        return os.environ["M17LINK_UPDATER_DATA"]
    if os.name == "nt":
        return os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "M17Link", "updater")
    return os.path.join(os.path.expanduser("~"), ".local", "share", "m17link-updater")


class Controller:
    def __init__(self, data_dir=None, tool_root=None, *, port=None, only_label=None, tool=None, **engine_kw):
        self.data_dir = os.path.abspath(data_dir or default_data_dir())
        repo = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        if os.path.commonpath([self.data_dir, repo]) == repo and os.path.exists(os.path.join(repo, ".git")):
            raise UpdateError("bad_request", "the data folder holds private files and must be outside the repository")
        self.config = self._config()
        self.tool = tool or FlashTool(tool_root or os.environ.get("M17LINK_RF_TOOL") or self.config.get("tool_root"))
        self.port = port or self.config.get("port")
        self.only_label = only_label or self.config.get("only_label")        # the Pi: radio B only
        self.store, self.registry, self.journal = Store(self.data_dir), device_mod.Registry(self.data_dir), Journal(self.data_dir)
        self.engine = Engine(self.data_dir, self.tool, self.store, self.registry, self.journal, **engine_kw)
        self.thread = None
        self.current_job = None
        self.lock = threading.Lock()
        self.engine.recover_jobs()

    def _config(self):
        try:
            with open(os.path.join(self.data_dir, "config.json"), "rb") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def devices(self):
        return [d for d in self.registry.all() if not self.only_label or d["label"] == self.only_label]

    def _record(self, device_id):
        for d in self.devices():
            if d["device_id"] == device_id:
                return d
        raise UpdateError("unknown_device", "not a radio this updater may touch")

    def busy(self):
        return bool(self.thread and self.thread.is_alive())

    def status(self, device_id=None):
        records = self.devices()
        rec = next((r for r in records if r["device_id"] == device_id), records[0] if records else None)
        jobs = [j for j in self.journal.jobs() if rec and j.get("device_id") == rec["device_id"]]
        if self.busy():
            latest = dict(self.current_job.data(), job_id=self.current_job.id)
        else:
            latest = jobs[-1] if jobs else None
        stuck = rec and self.journal.unresolved(rec["device_id"])
        tool = self.tool.describe()
        return {"schema": "fp31.update.view", "version": 1, "devices": [view.device(r) for r in records],
                "device": view.device(rec), "port": self.port, "busy": self.busy(),
                "tool": {"available": tool["available"], "commit": tool["commit"],
                         "problem_he": None if tool["available"] else he.error("tool_unavailable")},
                "artifacts": [view.artifact(m, rec, self.store) for m in self.store.list()],
                "job": view.job(latest), "needs_recovery": bool(stuck), "gateway": view.gateway(self.engine.leases),
                "needs_recovery_he": he.error("unresolved_job") if stuck else None}

    def authorize(self, sha, device_id, confirm):
        self._record(device_id)
        self.store.authorize(sha, device_id, confirm)

    def add_package(self, path):
        """A package, or the approved FP3 release image as the kit holds it."""
        try:
            return self.store.add_package(path)
        except UpdateError as e:
            if e.code != "package_corrupt":
                raise
            try:
                return releases.import_release(self.store, path)
            except UpdateError:
                raise e from None

    def settle(self, device_id, works):
        """The operator says, after a job, whether the radio is on and normal. It records that, and only if it is, gives a
        held cable back to the gateway. Nothing is written to the radio."""
        with self.lock:
            if self.busy():
                raise UpdateError("updater_busy", "a job is running")
            record = self._record(device_id)
            entry = library.of(record)["installed"]
            if entry and entry["reboot"] == "unconfirmed":
                identity = "not_checked" if works and entry["identity"] == "no_answer" else entry["identity"]
                library.observed(record, reboot="confirmed" if works else "failed", identity=identity)
                self.registry.save(record)
                if entry["artifact"]:
                    self.store.record_install(entry["artifact"], device_id, entry["job_id"], bytes="verified",
                                              reboot=entry["reboot"], identity=identity, by="operator, later")
            return {"gateway": self.engine.leases.restore() if works else "held" if self.engine.leases.holds_gateway() else "not_managed"}

    def start(self, kind, device_id, sha=None, confirm=None, port=None):
        """Returns the job id. The job runs on; status() and the events tell the rest."""
        with self.lock:
            if self.busy():
                raise UpdateError("updater_busy", "a job is running")
            record = self._record(device_id)
            port = port or self.port
            if not port:
                raise UpdateError("bad_request", "no serial port chosen")
            if kind in WRITES:
                digest = (record.get("stock_app_sha256") if kind == "restore_stock" else library.recovery_image(record)
                          if sha is None else (record.get("previous_app") or {}).get("sha256") if sha == "before" else sha)
                if not digest or (confirm or "").strip().lower() != digest[-8:]:
                    raise UpdateError("confirmation_mismatch", "type the last 8 digits of the SHA-256 that will be written")
            job = self.engine.create(kind, device_id, port, sha)
            self.current_job = job
            self.thread = threading.Thread(target=self.engine.run, args=(job,), name="m17link-update", daemon=False)
            self.thread.start()
            return job.id

    def cancel(self, job_id):
        self.engine.cancel(job_id)

    def restarted(self, job_id, ok=True):
        self.engine.confirm_restarted(job_id, ok)

    def wait(self, timeout=None):
        if self.thread:
            self.thread.join(timeout)
