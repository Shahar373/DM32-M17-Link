# SPDX-License-Identifier: MIT
"""One append-only file per job, flushed to disk before the step it announces. A process that dies leaves the last thing
it was about to do, and that is what decides afterwards whether the radio may have been written."""
import glob
import json
import os
import time

TERMINAL = ("DONE", "ABORTED", "FAILED", "UNKNOWN")
TOUCHED = ("WRITING", "VERIFYING", "WAIT_RESTART", "CHECKING")    # from here the radio's flash may differ


class Journal:
    def __init__(self, root):
        self.root = os.path.join(os.path.abspath(root), "jobs")

    def _path(self, job_id):
        return os.path.join(self.root, job_id + ".jsonl")

    def append(self, job_id, type_, data):
        os.makedirs(self.root, exist_ok=True)
        rec = {"seq": time.time_ns(), "ts": time.time(), "type": type_, "data": dict(data, source="updater", job_id=job_id)}
        with open(self._path(job_id), "ab") as f:
            f.write((json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        return rec

    def events(self, job_id):
        out = []
        try:
            with open(self._path(job_id), "rb") as f:
                rows = f.read().split(b"\n")
        except FileNotFoundError:
            return out
        for row in rows:
            try:
                out.append(json.loads(row))
            except ValueError:
                continue                    # a line cut by a power failure announces nothing
        return out

    def summary(self, job_id):
        """The job as its file tells it: the last data of every kind."""
        s = {"job_id": job_id}
        for e in self.events(job_id):
            s.update({k: v for k, v in e["data"].items() if v is not None})
            s["ts"] = e["ts"]
        return s

    def jobs(self):
        found = [self.summary(os.path.basename(p)[:-6]) for p in glob.glob(os.path.join(glob.escape(self.root), "*.jsonl"))]
        return sorted((s for s in found if "state" in s), key=lambda s: s["ts"])

    def unresolved(self, device_id):
        """The newest job of this radio that may have left it half written, unless a later job verified the flash."""
        for s in reversed(self.jobs()):
            if s.get("device_id") != device_id:
                continue
            if s.get("verified"):
                return None
            if s["state"] in ("FAILED", "UNKNOWN") and s.get("touched"):
                return s
        return None
