# SPDX-License-Identifier: MIT
"""The controller under both UIs: one job at a time, in its own thread. Also the second confirmation (C15): a job that
writes names the radio and the digest."""
import contextlib
import json
import os
import threading

from . import facts, library, releases, device as device_mod
from . import texts_he as he
from . import view
from .engine import WRITES, Engine
from .errors import UpdateError
from .journal import Journal, TERMINAL
from .paths import inside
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
        if inside(self.data_dir, repo) and os.path.exists(os.path.join(repo, ".git")):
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
            latest = dict(self.current_job.data(), job_id=self.current_job.id, busy=True)
        else:
            latest = jobs[-1] if jobs else None
            job_here = self.current_job
            if latest and job_here and latest["job_id"] == job_here.id and latest["state"] not in TERMINAL:
                latest = dict(job_here.data(), job_id=job_here.id)      # its end could not be recorded (S8-45)
        stuck = rec and self.journal.unresolved(rec["device_id"])
        tool = self.tool.describe()
        job, gateway = view.job(latest, stuck), view.gateway(self.engine.leases)
        can_check = bool(stuck and (stuck.get("facts") or {}).get("flash") == "verified")
        behind = bool(job and job["gateway_next"] != "none" and job["gateway"] in ("not_restored", "unknown"))
        can_give_back = bool(rec and gateway["managed"] and not self.busy() and not self.journal.any_unresolved()
                             and (gateway["held"] or behind))
        return {"schema": "fp31.update.view", "version": 1, "devices": [view.device(r) for r in records],
                "device": view.device(rec), "port": self.port, "busy": self.busy(),
                "tool": {"available": tool["available"], "commit": tool["commit"],
                         "problem_he": None if tool["available"] else he.error("tool_unavailable")},
                "artifacts": [view.artifact(m, rec, self.store) for m in self.store.list()],
                "job": job, "needs_recovery": bool(stuck), "gateway": gateway,
                "needs_recovery_he": (he.UNCONFIRMED_BLOCKS if can_check else he.JOURNAL_LOST if stuck.get("lost")
                                      else he.error("unresolved_job")) if stuck else None,
                "no_way_back_he": he.NO_WAY_BACK if stuck and not library.recovery_image(rec) else None,
                "can_check": can_check, "can_give_back": can_give_back,
                # after a good installation whose gateway is behind, no screen offers another write
                "offer_recovery": not (job and job["firmware_installed"] and job["gateway_next"] != "none" and not stuck)}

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

    def give_back(self, device_id):
        """The operator returns the cable, or asks whether the gateway has it. It confirms nothing about a radio and is
        refused while any installation is unresolved (flash, start or identity): that needs a check or a recovery."""
        with self.lock:
            if self.busy():
                raise UpdateError("updater_busy", "a job is running")
            self._record(device_id)
            stuck = self.journal.any_unresolved()
            if stuck:
                half = (stuck.get("facts") or {}).get("recovery_required", True)
                raise UpdateError("recovery_required" if half else "check_required",
                                  f"job {stuck['job_id']} is not settled")
            back = self.engine.leases.restore()
            self._record_gateway(device_id, back)
            return {"gateway": back}

    def _record_gateway(self, device_id, back):
        """The last job of this radio learns where the gateway is now. Nothing else of it changes."""
        jobs = [j for j in self.journal.jobs() if j.get("device_id") == device_id]
        if not jobs or (jobs[-1].get("facts") or {}).get("gateway") in (None, "not_applicable", back):
            return
        job = jobs[-1]
        f = dict(job["facts"], gateway=back)
        data = {"kind": job.get("kind"), "device_id": device_id, "state": job["state"], "facts": f,
                **facts.answers(job["state"], f)}
        self.journal.append(job["job_id"], "update.gateway", data)
        if self.engine.emit_cb:
            with contextlib.suppress(Exception):
                self.engine.emit_cb("update.gateway", dict(data, job_id=job["job_id"]))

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
                          if sha is None else (record.get("previous_app") or {}).get("sha256") if sha == "before"
                          else (record.get("saved_unknown") or {}).get("sha256") if sha == "saved" else sha)
                if not digest or (confirm or "").strip().lower() != digest[-8:]:
                    raise UpdateError("confirmation_mismatch", "type the last 8 digits of the SHA-256 that will be written")
            job = self.engine.create(kind, device_id, port, sha)
            self.current_job = job
            self.thread = threading.Thread(target=self.engine.run, args=(job,), name="m17link-update", daemon=False)
            self.thread.start()
            return job.id

    def cancel(self, job_id):
        self.engine.cancel(job_id)

    def radio_off(self, job_id, ok=True):
        self.engine.confirm_radio_off(job_id, ok)

    def restarted(self, job_id, ok=True):
        self.engine.confirm_restarted(job_id, ok)

    def wait(self, timeout=None):
        if self.thread:
            self.thread.join(timeout)
