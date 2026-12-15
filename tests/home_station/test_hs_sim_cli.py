# SPDX-License-Identifier: MIT
"""The simulated receiver (through the real SessionLog/Bridge/MockBotApi), the one-command offline demo, and the CLI.
Everything offline: no radio, no serial port, no real Telegram."""
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.request

import pytest
from .conftest import ROOT, make_cfg

from m17link_home.station import HomeStation

PY = sys.executable
ENV = dict(os.environ, PYTHONPATH=os.pathsep.join(
    os.path.join(ROOT, p) for p in ("home_station", "gateway", "sdr", os.path.join("host", "sdk", "python"), "tools")))


def cli(*args, stdin=None, check=False):
    r = subprocess.run([PY, "-m", "m17link_home", *args], capture_output=True, text=True, env=ENV, input=stdin,
                       timeout=120)
    if check:
        assert r.returncode == 0, r.stderr
    return r


def wait(pred, timeout=15.0, step=0.1):
    end = time.time() + timeout
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(step)
    return pred()


# ---- the simulated receiver ---------------------------------------------------------------------------------------
@pytest.fixture
def sim(tmp_path):
    hs = HomeStation(make_cfg(tmp_path, receiver={"adapter": "simulated", "poll_interval_s": 0.2}), start=False)
    hs.sim.rate = 0                               # only what the test asks for
    hs.sim.start()
    yield hs
    try:
        hs.sim.stop(clean=True)
    except Exception:  # noqa: BLE001
        pass
    hs.sup.stop()
    hs.db.close()


def all_msgs(hs):
    return hs.list_messages(limit=1000)["items"]


def test_simulated_messages_are_labelled_and_policy_applies(sim):
    sim.sim.burst(15)
    assert wait(lambda: (sim.ingest_once(), len(all_msgs(sim)) >= 15)[1])
    assert {m["label"] for m in all_msgs(sim)} == {"SIMULATED"}
    allowed = lambda: [m for m in all_msgs(sim) if m["src"] != "SIM9XRAY"]  # noqa: E731
    assert wait(lambda: (sim.ingest_once(), all(m["fwd_state"] == "forwarded" for m in allowed()))[1], 30)
    for m in all_msgs(sim):
        if m["src"] == "SIM9XRAY":                # not on the allow-list: never forwarded
            assert m["fwd_state"] == "filtered"
    sent = sim.sim.api.sent
    assert len(sent) == len(allowed()) and "SIM9XRAY" not in json.dumps(sent, default=str)


def test_simulated_disconnect_and_reconnect(sim):
    sim.sim.disconnect()
    assert sim.sim.receiver_status()["status"] == "NO_DEVICE"
    sim.sim.reconnect()
    sim.sim.burst(1)
    assert wait(lambda: (sim.ingest_once(), len(all_msgs(sim)) >= 1)[1])
    evs = json.dumps(sim.events(limit=200), default=str)
    assert "unplugged" in evs.lower() or "device_lost" in evs.lower() or "reconnect" in evs.lower()


def test_simulated_crash_marks_unsent_messages_interrupted(sim):
    sim.sim.telegram_outage(True)                 # keep them queued
    sim.sim.burst(5)
    assert wait(lambda: (sim.ingest_once(), len(all_msgs(sim)) >= 5)[1])
    sim.sim.stop(clean=False)
    sim.sim.start()                               # a new session; the old one has no SESSION_END
    for _ in range(3):
        sim.ingest_once()
        time.sleep(0.3)
    states = {m["fwd_state"] for m in all_msgs(sim) if m["src"] != "SIM9XRAY"}
    assert "interrupted" in states and "forwarded" not in states


def test_simulated_telegram_outage_is_visible_and_recovers(sim):
    sim.sim.telegram_outage(True)
    sim.sim.burst(3)
    time.sleep(1.5)
    sim.ingest_once()
    assert not sim.sim.api.sent
    sim.sim.telegram_outage(False)
    assert wait(lambda: len(sim.sim.api.sent) >= 1, timeout=30)
    assert wait(lambda: (sim.ingest_once(), any(m["fwd_state"] == "forwarded" for m in all_msgs(sim)))[1], 20)


# ---- the offline demo ---------------------------------------------------------------------------------------------
def test_offline_demo_serves_and_opens_no_device(tmp_path):
    p = subprocess.Popen([PY, "-m", "m17link_home", "demo", "--port", "18071", "--data-dir", str(tmp_path),
                          "--seconds", "40"], env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        tokf = tmp_path / "demo-admin.token"
        assert wait(lambda: tokf.exists() and tokf.read_text().strip(), 20)
        assert oct(os.stat(tokf).st_mode & 0o777) == "0o600"
        tok = tokf.read_text().strip()

        def get(path):
            rq = urllib.request.Request(f"http://127.0.0.1:18071{path}", headers={"Authorization": f"Bearer {tok}"})
            with urllib.request.urlopen(rq, timeout=5) as r:
                return json.load(r)
        assert wait(lambda: _ok(lambda: get("/api/v1/overview")), 20)
        assert wait(lambda: _ok(lambda: get("/api/v1/messages")["items"]), 30)
        assert {m["label"] for m in get("/api/v1/messages")["items"]} == {"SIMULATED"}
        # the demo never opens a device node, a serial port or a non-loopback socket
        fds = [os.readlink(f"/proc/{p.pid}/fd/{f}") for f in os.listdir(f"/proc/{p.pid}/fd")
               if os.path.exists(f"/proc/{p.pid}/fd/{f}")]
        assert not [f for f in fds if f.startswith("/dev/") and not f.startswith(("/dev/null", "/dev/urandom",
                                                                                    "/dev/pts", "/dev/shm"))]
        socks = {f[8:-1] for f in fds if f.startswith("socket:[")}
        for tab in ("tcp", "tcp6"):
            path = f"/proc/{p.pid}/net/{tab}"
            if not os.path.exists(path):
                continue
            for line in open(path).read().splitlines()[1:]:
                col = line.split()
                if col[9] in socks and col[3] != "0A":     # an established/connecting socket of this process
                    remote = col[2].split(":")[0]
                    assert remote in ("0100007F", "00000000000000000000000001000000",
                                      "0000000000000000FFFF00000100007F"), line   # loopback only
    finally:
        p.send_signal(signal.SIGINT)
        out = p.communicate(timeout=30)[0]
    assert "SIMULATED" in out


def _ok(fn):
    try:
        return fn()
    except Exception:  # noqa: BLE001
        return None


# ---- the CLI ------------------------------------------------------------------------------------------------------
def write_conf(tmp_path, extra=""):
    d = tmp_path / "data"
    txt = (f'[station]\nname = "T"\ndata_dir = "{d}"\nrun_dir = "{tmp_path / "run"}"\n'
           f'[receiver]\nadapter = "sdr-worker"\nsessions_dir = "{d / "sessions"}"\n'
           f'status_file = "{tmp_path / "run" / "receiver-status.json"}"\n'
           f'[backup]\ndir = "{d / "backups"}"\n' + extra)
    p = tmp_path / "home.toml"
    p.write_text(txt)
    os.makedirs(d, exist_ok=True)
    return str(p)


def test_cli_check_config_and_example(tmp_path):
    c = write_conf(tmp_path)
    assert "configuration OK" in cli("--config", c, "check-config", check=True).stdout
    bad = tmp_path / "bad.toml"
    bad.write_text('[dashboard]\nbind = "0.0.0.0"\nport = "x"\n')
    assert cli("--config", str(bad), "check-config").returncode == 2
    ex = cli("example-config", check=True).stdout
    import tomllib
    doc = tomllib.loads(ex)
    assert doc["dashboard"]["bind"] == "127.0.0.1"
    assert not re.search(r'(token|password)\s*=\s*"[^"]+"', ex)
    assert "M17Link Home Station" in cli("--version", check=True).stdout


def test_cli_tokens(tmp_path):
    c = write_conf(tmp_path)
    r = cli("--config", c, "token", "create", "ops", "admin", "--ttl", "2", check=True)
    tok = r.stdout.strip()
    assert tok.startswith("m17hs_") and "Shown once" in r.stderr
    lst = cli("--config", c, "token", "list", check=True).stdout
    assert "ops" in lst and tok not in lst            # the secret is never listed
    prefix = tok.split("_")[1]
    assert cli("--config", c, "token", "revoke", prefix, check=True).stdout.startswith("revoked 1")
    assert "revoked" in cli("--config", c, "token", "list", check=True).stdout
    assert cli("--config", c, "token", "revoke", "nope").returncode == 1
    assert cli("--config", c, "token", "create").returncode == 2


def test_cli_redact_stdin_and_diagnostics(tmp_path):
    secret = "123456789:AAH" + "x" * 30
    r = cli("diagnostics", "--redact-stdin",
            stdin=f"url https://api.telegram.org/bot{secret}/sendMessage\nm17hs_abcd_{'z' * 40}\nplain\n", check=True)
    assert secret not in r.stdout and "z" * 40 not in r.stdout and "plain" in r.stdout
    c = write_conf(tmp_path)
    out = tmp_path / "diag.json"
    cli("--config", c, "diagnostics", "--out", str(out), check=True)
    assert oct(os.stat(out).st_mode & 0o777) == "0o600"
    json.loads(out.read_text())


def test_cli_backup_verify_restore(tmp_path):
    c = write_conf(tmp_path)
    cli("--config", c, "token", "create", "a", "admin", check=True)
    r = cli("--config", c, "backup", "--tag", "t1", check=True)
    path = str(tmp_path / "data" / "backups" / json.loads(r.stdout)["file"])
    assert cli("--config", c, "verify-backup", path, check=True).returncode == 0
    assert cli("--config", c, "restore", path).returncode != 0          # needs --yes
    assert cli("--config", c, "restore", path, "--yes", check=True).returncode == 0
    assert cli("--config", c, "integrity", check=True).returncode == 0


def test_cli_discover_reads_only(tmp_path):
    r = cli("discover", "--json", "--run-dir", str(tmp_path))
    assert r.returncode in (0, 1)
    rep = json.loads(r.stdout)
    assert isinstance(rep, dict)
    assert os.listdir(tmp_path) == []                 # discovery writes nothing


def test_cli_receiver_subcommand_dispatch(tmp_path):
    # `receiver` goes to the worker, which refuses a missing config with a configuration exit code (never a device)
    r = cli("receiver", "--config", str(tmp_path / "missing.toml"))
    assert r.returncode != 0
