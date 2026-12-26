# SPDX-License-Identifier: MIT
"""One append-only file per job, flushed to disk before the step it announces. A process that dies leaves the last thing
it was about to do, and that is what decides afterwards whether the radio may have been written.

The order of things is ``seq``, which only rises, not the clock (S8-42). A file that cannot be read says nothing, and
that is not "nothing happened": it counts as an open installation until a write of the radio ends DONE (S8-43)."""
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
        rec = {"seq": max(time.time_ns(), self._last_seq() + 1), "ts": time.time(), "type": type_,
               "data": dict(data, source="updater", job_id=job_id)}
        with open(self._path(job_id), "a+b") as f:
            if f.tell():
                f.seek(-1, os.SEEK_END)
                if f.read(1) != b"\n":
                    f.write(b"\n")          # a line cut by a power failure does not swallow the next one
            f.write((json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        return rec

    def _ids(self):
        return [os.path.basename(p)[:-6] for p in glob.glob(os.path.join(glob.escape(self.root), "*.jsonl"))]

    def _read(self, job_id):
        """-> (the records that can be read, whether something there cannot)"""
        out, bad = [], False
        try:
            with open(self._path(job_id), "rb") as f:
                rows = f.read().split(b"\n")
        except FileNotFoundError:
            return out, False
        except OSError:
            return out, True
        for row in rows:
            if not row:
                continue
            try:
                e = json.loads(row)
                e["seq"], e["ts"], e["data"]["job_id"]
                out.append(e)
            except (ValueError, TypeError, KeyError):
                bad = True
        return out, bad or not out

    def _last_seq(self):
        return max((e["seq"] for j in self._ids() for e in self._read(j)[0]), default=0)

    def events(self, job_id):
        return self._read(job_id)[0]

    def summary(self, job_id):
        """The job as its file tells it: the last data of every kind. ``damaged``: it cannot be read to its end."""
        s = {"job_id": job_id}
        events, bad = self._read(job_id)
        for e in events:
            s.update({k: v for k, v in e["data"].items() if v is not None})
            s["ts"], s["seq"] = e["ts"], e["seq"]
        if bad and s.get("state") not in TERMINAL:
            s["damaged"] = True
        return s

    def jobs(self):
        found = [self.summary(j) for j in self._ids()]
        return sorted((s for s in found if "state" in s), key=lambda s: s["seq"])

    def unreadable(self):
        """Files that do not even say which job or radio they were about."""
        return sorted(j for j in self._ids() if "state" not in self.summary(j))

    def _lost(self, jobs):
        """An unreadable file that no later DONE write has answered for."""
        answered = {j for s in jobs if s["state"] == "DONE" for j in s.get("settles_damaged") or ()}
        lost = [j for j in self.unreadable() if j not in answered]
        return lost and {"job_id": lost[0], "lost": True, "state": "UNKNOWN", "kind": "update", "next": "recover",
                         "facts": {"flash": "unknown", "boot": "unconfirmed", "identity": "unknown", "recovery_required": True}}

    def any_unresolved(self):
        jobs = self.jobs()
        found = next((s for s in (self._open(d, jobs) for d in {j.get("device_id") for j in jobs}) if s), None)
        return found or self._lost(jobs) or None

    def unresolved(self, device_id):
        """The job that says the newest thing about an installation of this radio, unless that is DONE: a write that
        reached the radio, or a check that settled one. Until then no other update starts (UPDATER_REVIEW S1-9)."""
        jobs = self.jobs()
        mine = [s for s in jobs if s.get("device_id") == device_id]
        found = self._open(device_id, jobs)
        lost = not found and self._lost(mine)
        return found or (dict(lost, device_id=device_id) if lost else None)

    @staticmethod
    def _open(device_id, jobs):
        for s in reversed(jobs):
            if s.get("device_id") != device_id:
                continue
            flash = (s.get("facts") or {}).get("flash", "not_written")
            if s.get("kind") == "check" and s["state"] in ("ABORTED", "CREATED", "LEASED", "WAIT_RESTART", "CHECKING"):
                continue                        # it settled nothing
            if s.get("kind") not in ("identify", "config_backup") and (flash != "not_written" or s.get("touched")
                                                                       or s.get("damaged")):
                return None if s["state"] == "DONE" else s
        return None
