# SPDX-License-Identifier: MIT
"""m17gw (deployment/oldsdr) in a temporary home with a fake systemctl that really starts and stops the gateway program. HOST: no systemd, no Pi.

The slow test builds a release, makes a virtual environment and the native library, switches from an "original" service to it and goes back."""
from __future__ import annotations

import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tarfile
import tomllib
from pathlib import Path

import pytest

import m17link_vgw
from m17link_vgw.config import load

GW = Path(__file__).resolve().parents[2]
TOOL = GW / "deployment/oldsdr/m17gw"
PROFILES = GW / "deployment/oldsdr/profiles"
pytestmark = pytest.mark.integration
OLD = "m17link-rsp1b-rx.service"

# is-active / start / stop / restart for "units" whose ExecStart is read from ~/.config/systemd/user, with %h and %i filled in
FAKE = r'''#!/usr/bin/env python3
import os, re, shlex, signal, subprocess, sys, time
a = [x for x in sys.argv[1:] if x != "--user"]
home = os.environ["HOME"]; run = home + "/units-run"; os.makedirs(run, exist_ok=True)
open(home + "/systemctl.log", "a").write(" ".join(a) + "\n")
def alive(u):
    try:
        pid = int(open(f"{run}/{u}").read()); os.kill(pid, 0)
        return pid if open(f"/proc/{pid}/stat").read().split(") ")[1][0] != "Z" else 0
    except (OSError, ValueError): return 0
def stop(u):
    p = alive(u)
    if p:
        os.kill(p, signal.SIGINT)
        for _ in range(100):
            if not alive(u): break
            time.sleep(.1)
def start(u):
    base, _, inst = u.removesuffix(".service").partition("@")
    f = home + "/.config/systemd/user/" + (base + "@.service" if inst else u)
    t = open(f).read().replace("%h", home).replace("%i", inst)
    for c in re.findall(r"^Conflicts=(.*)$", t, re.M):
        for o in c.split():
            if o != u: stop(o)
    env = dict(os.environ)
    for e in re.findall(r"^Environment=(\w+)=(.*)$", t, re.M): env[e[0]] = e[1]
    p = subprocess.Popen(shlex.split(re.search(r"^ExecStart=(.*)$", t, re.M)[1]), env=env, cwd=re.search(r"^WorkingDirectory=(.*)$", t, re.M)[1],
                         stdout=open(home + "/" + u + ".log", "a"), stderr=subprocess.STDOUT, start_new_session=True)
    open(f"{run}/{u}", "w").write(str(p.pid))
if a[0] == "is-active":
    ok = alive(a[1]); print("active" if ok else "inactive"); sys.exit(0 if ok else 3)
if a[0] in ("stop", "restart"): stop(a[1])
if a[0] in ("start", "restart"): start(a[1])
'''


class Home:
    def __init__(self, path: Path):
        self.path = path
        (path / "bin").mkdir(parents=True)
        (path / "m17link").mkdir()
        for name, text in (("systemctl", FAKE), ("journalctl", '#!/bin/sh\necho "log line 123456789:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"\n'), ("lsusb", "#!/bin/sh\necho ID 1df7:3050 SDRplay\n")):
            (path / "bin" / name).write_text(text)
            (path / "bin" / name).chmod(0o755)
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        self.port = s.getsockname()[1]
        s.close()

    def tool(self, *a, code=0, **env):
        e = os.environ | {"HOME": str(self.path), "PATH": f"{self.path}/bin:{os.environ['PATH']}", "M17GW_TEST": "1",
                          "M17GW_SERIAL_GLOB": str(self.path / "serial/*")} | env
        r = subprocess.run([sys.executable, str(TOOL), *map(str, a)], capture_output=True, text=True, env=e, timeout=300)
        assert code is None or r.returncode == code, r.stdout + r.stderr
        return r.stdout + r.stderr

    def sim_config(self, name: str, data: str = "data-old") -> Path:
        f = self.path / "m17link" / f"{name}-gateway.toml"
        f.write_text(f'[gateway]\ncallsign = "N0GATE"\ndata_dir = "{self.path}/{data}"\n[server]\nport = {self.port}\n[radio]\nbackend = "simulator"\n'
                     '[telegram]\nenabled = true\nmode = "mock"\n# my own note\n')
        return f

    def stop_all(self):
        for f in (self.path / "units-run").glob("*") if (self.path / "units-run").exists() else []:
            subprocess.run([str(self.path / "bin/systemctl"), "stop", f.name], env=os.environ | {"HOME": str(self.path)}, timeout=30)


@pytest.fixture
def home(tmp_path):
    h = Home(tmp_path / "home")
    yield h
    h.stop_all()


def test_the_profiles_are_valid_and_careful():
    want = {"oldsdr-rsp1b-rx": ("rsp1b", False), "oldsdr-dm32-gateway": ("dm32", False), "oldsdr-dual-monitor": ("dm32", True), "oldsdr-simulator": ("simulator", False)}
    assert {p.stem for p in PROFILES.glob("*.toml")} == set(want)
    for n, (backend, monitor) in want.items():
        f = PROFILES / f"{n}.toml"
        c = load(str(f))
        assert (c.radio.backend, c.radio.rsp1b_monitor) == (backend, monitor)
        assert not c.radio.tx_enabled and not c.radio.dm32.voice_tx and not c.hddata.transmit and not c.hddata.real_transmit and not (c.hdlive.enabled or c.hdlive.transmit or c.hdlive.real_transmit) and not c.location.sharing_enabled
        assert c.telegram.mode == "mock" and not c.hddata.telegram and c.server.host == "127.0.0.1" and c.server.port == 8480 and c.security.auth_required
        assert c.messaging.hold_queued_after_restart
        if backend != "simulator":
            assert c.radio.frequency_hz == 431850000 and tomllib.loads(f.read_text())["gateway"]["data_dir"] == "~/m17link/gateway-data-rsp1b"
    for n in ("oldsdr-dm32", "oldsdr-rsp1b"):                                              # the earlier examples still load
        load(str(GW / f"deployment/raspberry-pi/profiles/{n}.toml"))


def test_serial_and_config_and_preflight_change_nothing(home):
    ser = home.path / "serial"
    ser.mkdir()
    assert "no serial adapter" in home.tool("serial")
    (ser / "usb-1a86_USB_Serial-if00-port0").write_text("")
    assert f'port = "{ser}/usb-1a86_USB_Serial-if00-port0"' in home.tool("serial")
    (ser / "usb-1a86_USB_Serial-if00-port1").write_text("")
    assert "More than one" in home.tool("serial")
    home.tool("config", "dm32")
    f = home.path / "m17link/dm32-gateway.toml"
    f.write_text(f.read_text() + "# mine\n")
    assert "never overwritten" in home.tool("config", "dm32", code=1) and "# mine" in f.read_text()
    before = {p: p.stat().st_mtime_ns for p in home.path.rglob("*") if "units-run" not in str(p) and p.name != "systemctl.log" and p.is_file()}
    t = home.tool("preflight", code=1)
    assert "still says EDIT" in t and "Tailscale" in t and "RSP1B on USB" in t
    assert before == {p: p.stat().st_mtime_ns for p in home.path.rglob("*") if "units-run" not in str(p) and p.name != "systemctl.log" and p.is_file()}
    log = (home.path / "systemctl.log").read_text()
    assert not any(ln.split()[0] in ("start", "stop", "restart", "enable", "disable", "daemon-reload") for ln in log.splitlines())
    assert "tailscale" not in log


def test_a_changed_archive_is_refused(home, tmp_path):
    d = tmp_path / "m17link-vgw-0.0-x"
    (d / "pkgs").mkdir(parents=True)
    (d / "pkgs/a").write_text("a")
    (d / "SHA256SUMS").write_text("0" * 64 + "  ./pkgs/a\n")
    a = tmp_path / "x.tar.gz"
    with tarfile.open(a, "w:gz") as t:
        t.add(d, d.name)
    assert "was changed" in home.tool("install", a, code=1) and not list((home.path / "m17link/releases").glob("m17link*"))


def counts(db: Path) -> int:
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    finally:
        con.close()


@pytest.mark.skipif(not shutil.which("cmake") or not shutil.which("cc"), reason="cmake or a C compiler is missing")
def test_install_switch_and_roll_back(home, tmp_path):
    env = os.environ | {"PYTHON": sys.executable}
    r = subprocess.run(["sh", str(GW / "deployment/raspberry-pi/make-release.sh"), "--no-web", "--out", str(tmp_path / "dist")], capture_output=True, text=True, env=env, timeout=120)
    assert r.returncode == 0, r.stderr
    archive = r.stdout.strip().splitlines()[-1]
    # the program that runs today: this checkout, started by the original unit
    units = home.path / ".config/systemd/user"
    units.mkdir(parents=True)
    old_cfg = home.sim_config("rsp1b")
    old_text = old_cfg.read_text()
    src = Path(m17link_vgw.__file__).resolve().parents[1]
    unit_text = f"[Service]\nWorkingDirectory={home.path}\nEnvironment=PYTHONPATH={src}\nExecStart={sys.executable} -m m17link_vgw run --config {old_cfg}\n"
    (units / OLD).write_text(unit_text)
    secret = home.path / ".config/m17link/telegram.token"
    secret.parent.mkdir(parents=True)
    secret.write_text("secret-of-the-user")
    (home.path / "data-old").mkdir()
    subprocess.run([str(home.path / "bin/systemctl"), "start", OLD], env=os.environ | {"HOME": str(home.path)}, check=True)
    for _ in range(3):
        if "answers on port" not in home.tool("health", code=None):
            subprocess.run(["sleep", "2"])

    t = home.tool("install", archive)
    name = Path(archive).name.removesuffix(".tar.gz")
    assert "was not touched" in t and (home.path / f"m17link/releases/{name}/vendor/m17link_hd").is_dir()
    assert "already installed" in home.tool("install", archive, code=1)
    assert OLD in home.tool("status", code=None)

    # a configuration that the release refuses: nothing moves
    good = old_cfg.read_text()
    old_cfg.write_text(good.replace('"simulator"', '"no-such"'))
    assert "Nothing was changed" in home.tool("activate", name, "--start", code=1)
    old_cfg.write_text(good)
    assert not (home.path / "m17link/gateway-current").exists()

    t = home.tool("activate", name, "--profile", "rsp1b", "--start")
    assert "the gateway answers" in t
    s = home.tool("status")
    assert "m17link-gateway@rsp1b.service" in s and "rollback goes to: the original program" in s and OLD in s
    db = home.path / "data-old/gateway.sqlite3"
    saved = next((home.path / "m17link/backups").glob("*-before-*")) / "gateway.sqlite3"
    n0 = counts(saved)
    assert old_cfg.read_text() == old_text and (units / OLD).read_text() == unit_text and secret.read_text() == "secret-of-the-user"
    assert not any("secret-of-the-user" in p.read_text(errors="ignore") for p in (home.path / "m17link/backups").rglob("*") if p.is_file())
    assert "must" not in home.tool("logs", code=None)
    assert all("AAAAAAAAAA" not in p.read_text() for p in (home.path / "m17link/logs").rglob("journal.txt"))

    # the way back is checked before anything stops: the original program does not know a section that was added since
    checks = home.path / "old-program.py"
    checks.write_text("import sys, pathlib\nif 'check-config' in sys.argv and '[hdlive]' in pathlib.Path(sys.argv[-1]).read_text():\n"
                      "    print('INVALID: hdlive: Extra inputs are not permitted', file=sys.stderr); sys.exit(2)\n"
                      "import runpy; sys.argv[0] = 'm17link_vgw'; runpy.run_module('m17link_vgw', run_name='__main__')\n")
    (units / OLD).write_text(unit_text.replace(" -m m17link_vgw run", f" {checks} run"))
    old_cfg.write_text(old_text + "[hdlive]\nenabled = false\n")
    t = home.tool("rollback", "--start", code=1)
    assert "Extra inputs" in t and "add --config" in t and "m17link-gateway@rsp1b.service" in home.tool("status")
    assert "the earlier gateway answers" in home.tool("rollback", "--start", "--config") and old_cfg.read_text() == old_text
    assert any("[hdlive]" in p.read_text() for p in (home.path / "m17link/backups").glob("*-before-old-config/rsp1b-gateway.toml"))
    old_cfg.write_text(old_text + "[hdlive]\nenabled = false\n")
    t = home.tool("activate", name, "--profile", "rsp1b", "--start", code=1)
    assert "no way back" in t and OLD in home.tool("status", code=None)
    old_cfg.write_text(old_text)
    (units / OLD).write_text(unit_text)
    assert "the gateway answers" in home.tool("activate", name, "--profile", "rsp1b", "--start")
    saved = sorted((home.path / "m17link/backups").glob("*-before-*"))[-1] / "gateway.sqlite3"
    n0 = counts(saved)
    assert "M17GW_HOME is not used" in home.tool("status", code=1, M17GW_HOME="/nowhere")

    # the receiver is lent to another program and comes back
    assert "is free" in home.tool("sdr", "release") and "nothing answers" in home.tool("health", code=1)
    home.tool("sdr", "reclaim")
    con = sqlite3.connect(db, timeout=10)
    con.execute("INSERT INTO kv(key,value) VALUES('after-the-switch','1')")
    con.commit()
    con.close()

    # back to the original program, with the database of that moment
    assert "stopped" in home.tool("rollback", "--database", code=1)
    t = home.tool("rollback", "--start", "--database")
    assert "the earlier gateway answers" in t and not (home.path / "m17link/gateway-current").exists()
    con = sqlite3.connect(db)
    assert con.execute("SELECT COUNT(*) FROM kv WHERE key='after-the-switch'").fetchone()[0] == 0 and counts(db) >= n0
    con.close()
    kept = next((home.path / "m17link/backups").glob("*-before-restore")) / "gateway.sqlite3"
    con = sqlite3.connect(kept)
    assert con.execute("SELECT COUNT(*) FROM kv WHERE key='after-the-switch'").fetchone()[0] == 1
    con.close()
    assert "nothing to go back to" in home.tool("rollback", code=1)
    assert json.loads((home.path / "m17link/gateway-state.json").read_text())["release"] is None

    # a release that does not come up: the tool goes back by itself
    broken = home.path / f"m17link/releases/{name}-broken"
    shutil.copytree(home.path / f"m17link/releases/{name}", broken, symlinks=True)
    (broken / "deployment/oldsdr/m17link-gateway@.service").write_text(
        f"[Service]\nWorkingDirectory={home.path}\nExecStart=/bin/false\n")
    t = home.tool("activate", broken.name, "--start", code=1)
    assert "Going back" in t and "the earlier gateway answers" in t
