# SPDX-License-Identifier: MIT
"""How the gateway talks to the updater on the Pi: files in one directory. The gateway writes a request; the updater
service, a separate process that owns the flashing, publishes status. No port is opened and nothing survives a restart to
be executed later: a request older than MAX_AGE is discarded."""
import json
import os
import time
import uuid

from . import layout, texts_he
from .errors import UpdateError

MAX_AGE = 30.0
ACTIONS = {"start": ("kind", "device_id", "sha256", "confirm"), "authorize": ("sha256", "device_id", "confirm"),
           "cancel": ("job_id",), "restarted": ("job_id", "ok"), "radio_off": ("job_id", "ok"),
           "give_back": ("device_id",)}
WEB_KINDS = ("update", "recover", "check", "identify", "config_backup")      # restoring the maker's firmware stays on the PC


def _write(path, obj):
    layout.write_atomic(path, json.dumps(obj, ensure_ascii=False).encode("utf-8"))


class Client:
    """The gateway's side."""

    def __init__(self, root, clock=time.time):
        self.root, self.clock = root, clock

    def status(self):
        try:
            with open(os.path.join(self.root, "status.json"), "rb") as f:
                s = json.load(f)
        except (OSError, ValueError):
            return {"online": False}
        s["online"] = self.clock() - s.get("published", 0) < 10
        return s

    def request(self, action, wait_s=5.0, **fields):
        if action not in ACTIONS:
            raise UpdateError("bad_request", "unknown action")
        if not self.status()["online"]:
            raise UpdateError("updater_busy", "the updater service is not running", retryable=True)
        rid = uuid.uuid4().hex
        _write(os.path.join(self.root, "requests", rid + ".json"),
               {"id": rid, "at": self.clock(), "action": action, **{k: fields.get(k) for k in ACTIONS[action]}})
        answer, end = os.path.join(self.root, "answers", rid + ".json"), time.monotonic() + wait_s
        while time.monotonic() < end:
            try:
                with open(answer, "rb") as f:
                    out = json.load(f)
                os.remove(answer)
                return out
            except (OSError, ValueError):
                time.sleep(0.05)
        return {"ok": None}                 # not answered: unknown, the status will tell


class Server:
    """The updater service's side."""

    def __init__(self, root, controller, clock=time.time):
        self.root, self.ctl, self.clock = root, controller, clock
        for d in ("requests", "answers"):
            os.makedirs(os.path.join(root, d), exist_ok=True)
        for d in ("requests", "answers"):   # whatever was asked before this start is not done now
            for n in os.listdir(os.path.join(root, d)):
                os.remove(os.path.join(root, d, n))

    def _do(self, req):
        a = req["action"]
        if a == "start":
            if req.get("kind") not in WEB_KINDS:
                raise UpdateError("bad_request", "this kind is not offered on the web")
            return {"job_id": self.ctl.start(req["kind"], req["device_id"], req.get("sha256"), req.get("confirm"))}
        if a == "authorize":
            self.ctl.authorize(req["sha256"], req["device_id"], req.get("confirm"))
        elif a == "cancel":
            self.ctl.cancel(req["job_id"])
        elif a == "radio_off":
            self.ctl.radio_off(req["job_id"], req["ok"] is True)
        elif a == "restarted":
            self.ctl.restarted(req["job_id"], req["ok"] is True)
        elif a == "give_back":
            return self.ctl.give_back(req["device_id"])
        return {}

    def step(self):
        folder = os.path.join(self.root, "requests")
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".json"):
                continue
            path = os.path.join(folder, name)
            try:
                with open(path, "rb") as f:
                    req = json.load(f)
            except (OSError, ValueError):
                req = None
            os.remove(path)                 # taken once, whatever happens next
            if not req or name != f"{req.get('id')}.json" or not name[:-5].isalnum():
                continue
            if self.clock() - req.get("at", 0) > MAX_AGE or req.get("action") not in ACTIONS:
                continue
            try:
                out = {"ok": True, **self._do(req)}
            except UpdateError as e:
                out = {"ok": False, "error": e.as_dict(), "error_he": texts_he.error(e.code)}
            except (KeyError, TypeError) as e:
                out = {"ok": False, "error": UpdateError("bad_request", str(e)).as_dict(), "error_he": texts_he.error("bad_request")}
            _write(os.path.join(self.root, "answers", name), out)
        _write(os.path.join(self.root, "status.json"), dict(self.ctl.status(), published=self.clock()))
