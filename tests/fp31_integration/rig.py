# SPDX-License-Identifier: MIT
"""Real processes, real locks and a real serial device file; only the radio is made up. SIMULATION: no radio, no RF.

A pseudo-terminal stands for the cable: its device file is opened with pyserial like a USB port. `SimRadio` answers on
the other end with the SDK's simulated radio. `Gateway` is `python -m m17link_vgw run` in its own process."""
from __future__ import annotations

import json
import os
import select
import socket
import subprocess
import sys
import threading
import time
import tty
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CALL, FIELD = "SIM1GW", "SIM2FLD"


def environment(run_dir, *paths):
    """For a child process: the shared lock folder, the code of this tree, and pty_lines (a pseudo-terminal has no DTR)."""
    return dict(os.environ, M17LINK_RUN_DIR=str(run_dir), PYTHONPATH=os.pathsep.join([str(HERE / "pty_lines"), *(str(ROOT / p) for p in paths)]))


def wait(cond, what, timeout=20.0):
    end = time.monotonic() + timeout
    while True:
        v = cond()
        if v:
            return v
        if time.monotonic() > end:
            raise AssertionError(f"not within {timeout} s: {what}")
        time.sleep(0.05)


class Cable:
    """The device file of a cable, and every byte that a program wrote into it."""

    def __init__(self):
        self.master, self.slave = os.openpty()
        tty.setraw(self.slave)
        self.port = os.ttyname(self.slave)
        self.written = 0
        self.radio = None
        self._end = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def _run(self):
        while not self._end.is_set():
            if select.select([self.master], [], [], 0.005)[0]:
                b = os.read(self.master, 4096)
                self.written += len(b)
                if self.radio:
                    self.radio.gateway_radio.write(b)
            if self.radio:
                self.radio.tick()
                out = self.radio.gateway_radio.read()
                if out:
                    os.write(self.master, out)

    def connect_radio(self):
        from m17link_gateway.simworld import SimWorld
        from m17link import kiss as K
        from m17link_vgw.radio.dm32.simfixture import asks
        w = SimWorld(CALL, [FIELD], seed=7, gateway_operator_auto=True, gateway_radio={"report_channel": True})
        asks(w.gateway_radio)
        # A gateway that is set up for a cable refuses a radio that says it is a simulation, and it should. Here the cable is what
        # is under test, so this end does not say it.
        caps = w.gateway_radio._caps
        w.gateway_radio._caps = lambda *a: caps(*a) & ~K.CAP_SIMULATION
        self.radio = w
        return self

    def close(self):
        self._end.set()
        self._t.join(5)
        if self.radio:
            self.radio.close()
        os.close(self.master)
        os.close(self.slave)


class Program:
    """One of participants.py. `answer` is what it printed."""

    def __init__(self, name, port, dirs, extra=None):
        env = dict(environment(dirs[0]), **(extra or {}))
        self.name = name
        self.p = subprocess.Popen([sys.executable, str(HERE / "participants.py"), name, port, *map(str, dirs)], env=env, text=True,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        line = self.p.stdout.readline()
        if not line:
            raise AssertionError(f"{name} said nothing: {self.p.stderr.read()[-800:]}")
        self.answer = json.loads(line)
        self.held = self.answer.get("held") == self.p.pid

    def kill(self):
        if self.p.poll() is None:
            self.p.kill()
        self.p.communicate(timeout=10)

    def leave(self):
        self.p.communicate(timeout=10)


class Gateway:
    def __init__(self, tmp, cable, dirs):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.http = s.getsockname()[1]
        self.data, self.log, self.dirs, self.p = tmp / "gw", tmp / "gw.log", dirs, None
        self.conf = tmp / "gw.toml"
        self.conf.write_text(f"""
[gateway]
callsign = "{CALL}"
data_dir = "{self.data}"
[server]
host = "127.0.0.1"
port = {self.http}
[radio]
backend = "dm32"
tx_enabled = true
extra_lock_dirs = ["{dirs[1]}"]
[radio.dm32]
port = "{cable.port}"
[telegram]
enabled = false
""")
        self.env = environment(dirs[0], "host/sdk/python", "gateway/vgw", "gateway", "sdr", "station_map", "hddata", "datavoice")
        r = subprocess.run([sys.executable, "-m", "m17link_vgw", "token", "create", "test", "--role", "admin", "--config", str(self.conf)],
                           env=self.env, capture_output=True, text=True, check=True, timeout=60)
        self.token = r.stdout.split()[-1]

    def start(self):
        with open(self.log, "ab") as log:
            self.p = subprocess.Popen([sys.executable, "-m", "m17link_vgw", "run", "--config", str(self.conf)], env=self.env, stdout=log, stderr=log)
        wait(lambda: self.p.poll() is not None or self._up(), "the gateway answers", 60)
        assert self.p.poll() is None, self.log.read_text()[-1500:]
        return self

    def _up(self):
        try:
            return self.get("/health")
        except OSError:
            return None

    def call(self, method, path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.http}/api/v1{path}", method=method, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def get(self, path):
        return self.call("GET", path)[1]

    def lease(self, state=None, timeout=10.0):
        if state is None:
            return self.get("/radio/lease")
        return wait(lambda: (lambda s: s if s["state"] == state else None)(self.lease()), f"lease {state}", timeout)

    def connected(self):
        return wait(lambda: self.get("/status")["radio"]["state"] in ("connected", "rx"), "the radio is connected", 30)

    def access(self):
        return {"FP31_GATEWAY": f"http://127.0.0.1:{self.http}", "FP31_TOKEN": self.token}

    def revision(self):
        return self.get("/features")["contracts"]["fp31"]

    def kill(self):
        if self.p and self.p.poll() is None:
            self.p.kill()
            self.p.wait(10)

    def stop(self):
        if self.p and self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(20)
            except subprocess.TimeoutExpired:
                self.kill()
