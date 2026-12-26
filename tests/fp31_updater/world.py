# SPDX-License-Identifier: MIT
"""One simulated bench: a registered radio B that runs artifact 1, and artifact 2 ready to install."""
import pathlib
import threading

from m17link_updater import device, journal, lease, sim, store, tool
from m17link_updater.engine import Engine


class World:
    def __init__(self, tmp, rf_root, size=120000, changed=5, authorize=True, restart="yes", post_check=None, label="B"):
        self.tmp = pathlib.Path(tmp)
        self.tool = tool.FlashTool(rf_root)
        st, _ = self.tool.modules()
        self.v1 = sim.fixture_app(st, size=size)
        self.v2 = sim.fixture_app(st, seed=5, base=self.v1, changed_sectors=changed)
        self.radio = sim.SimRadio(self.tool, label, app=self.v1)
        self.data = self.tmp / "data"
        self.store = store.Store(self.data)
        self.registry = device.Registry(self.data)
        self.journal = journal.Journal(self.data)
        kit = self.radio.kit_folder(str(self.tmp / "kit"))
        self.record = self.registry.import_kit(kit, label, codec_valid=self.tool.codec_slot_valid)
        self.sha1 = self.store.add(*sim.artifact(self.v1, 1))
        self.sha2 = self.store.add(*sim.artifact(self.v2, 2))
        if authorize:
            for s in (self.sha1, self.sha2):
                self.store.authorize(s, self.record["device_id"], s[-8:])
        self.events = []
        self.leases = lease.LocalLease(str(self.tmp / "run"))
        self.asked = []
        self.engine = self.new_engine(restart, post_check)

    def answer(self, port):
        """GET_INFO as this radio's firmware would give it (SIMULATION)."""
        self.asked.append(port)
        return {"capabilities": (1 << 64) - 1, "callsign": self.record["callsign"], "firmware": "sim", "profile": "sim"}

    def new_engine(self, restart="yes", post_check=None):
        def emit(type_, data):
            self.events.append((type_, data))
            if data["user_action"] == "radio_off" and data["state"] == "WAIT_POWER":
                e.confirm_radio_off(data["job_id"])         # the operator: the radio is off
            if data["state"] == "WAIT_RESTART" and restart:
                e.confirm_restarted(data["job_id"], restart == "yes")
        e = Engine(str(self.data), self.tool, self.store, self.registry, self.journal, port_factory=self.radio.port,
                   leases=self.leases, emit=emit, post_check=post_check or self.answer, power_wait_s=10,
                   restart_wait_s=1, wire_time=self.radio.wire_time)
        return e

    def run(self, kind="update", sha="v2", **kw):
        sha = {"v1": self.sha1, "v2": self.sha2}.get(sha, sha)
        job = self.engine.create(kind, self.record["device_id"], "COM4", sha if kind in ("update", "recover") else None, **kw)
        self.engine.run(job)
        return job

    def app_region(self):
        from m17link_updater import layout
        return self.radio.images["progmem"][layout.APP_BASE:layout.CODEC_SLOT]

    def states(self):
        out = []
        for _, d in self.events:
            if not out or out[-1] != d["state"]:
                out.append(d["state"])
        return out
