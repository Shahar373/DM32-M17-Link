# SPDX-License-Identifier: MIT
"""FP3.1 S4: all-or-nothing port locks (S1-11) and the SDK's own commands (OW-1). HOST: real competing processes and
real lock files; a pseudo-terminal is the cable where a command opens one. No radio."""
from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

from m17link import lease, portlock
from m17link.devlock import DeviceBusy, DeviceLock, holder, key_for, lock_path
from m17link.transport import SerialTransport, TransportError

pytestmark = [pytest.mark.integration, pytest.mark.skipif(os.name != "posix", reason="pseudo-terminals")]
PORT, KEY = "/dev/ttyFAKE0", key_for("/dev/ttyFAKE0")

HOLDER = """
import sys, time
from m17link.devlock import DeviceLock
DeviceLock(sys.argv[1], sys.argv[2], "m17link-gateway").acquire()
print("held", flush=True)
time.sleep(60)
"""


def env(**more):
    return dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in sys.path if p), **more)


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    """shared (every program), gateway and phase10: the directories of one computer."""
    out = [tmp_path / n for n in ("shared", "gateway", "phase10")]
    for d in out:
        d.mkdir()
    monkeypatch.setenv("M17LINK_RUN_DIR", str(out[0]))
    monkeypatch.setattr(portlock, "GATEWAY_LOCK_DIRS", (str(out[1]), str(out[2])))
    return [str(d) for d in out]


@pytest.fixture
def held_by_another():
    running = []

    def start(directory, key=KEY):
        p = subprocess.Popen([sys.executable, "-c", HOLDER, directory, key], stdout=subprocess.PIPE, text=True, env=env())
        running.append(p)
        assert p.stdout.readline().strip() == "held"
        return p
    yield start
    for p in running:
        p.kill()
        p.communicate()


def free(dirs, key=KEY):
    return [holder(lock_path(d, key)) is None for d in dirs]


@pytest.mark.parametrize("bad", ["held", "absent", "not_a_directory", "empty"])
def test_one_required_directory_that_cannot_be_locked_locks_none(bad, dirs, tmp_path, held_by_another):
    shared, gateway, phase10 = dirs
    named = phase10
    if bad == "held":
        held_by_another(phase10)
    elif bad == "absent":
        named = str(tmp_path / "nowhere")
    elif bad == "not_a_directory":
        (tmp_path / "file").write_text("")
        named = str(tmp_path / "file")
    else:
        named = ""
    with pytest.raises(DeviceBusy):
        with lease.hold_port(PORT, "updater", "u", run_dir=gateway, extra_lock_dirs=[shared, named], generation=1, wait_s=0):
            raise AssertionError("got the port")
    assert free([shared, gateway]) == [True, True] and not (tmp_path / "nowhere").exists()
    assert lease.read_sidecar(gateway, KEY) is None


def test_a_managed_hand_over_does_not_make_up_the_gateways_directory(dirs, tmp_path):
    with pytest.raises(DeviceBusy, match="does not exist"):
        with lease.hold_port(PORT, "updater", "u", run_dir=str(tmp_path / "gone"), generation=3):
            raise AssertionError("got the port")
    assert not (tmp_path / "gone").exists()


def test_without_a_gateway_every_known_directory_is_locked(dirs, held_by_another):
    with lease.hold_port(PORT, "manual", "x"):
        assert free(dirs) == [False, False, False]
    p = held_by_another(dirs[2])                                  # a Phase 10 gateway has the port
    with pytest.raises(DeviceBusy):
        with lease.hold_port(PORT, "manual", "x", wait_s=0):
            raise AssertionError("got the port")
    assert free(dirs[:2]) == [True, True]
    p.kill()
    p.wait()
    with lease.hold_port(PORT, "manual", "x"):
        pass


AS_NOBODY = """
import os, sys
from m17link import portlock
from m17link.devlock import DeviceBusy
closed, shared = sys.argv[1], sys.argv[2]
os.setgid(65534); os.setuid(65534)
portlock.GATEWAY_LOCK_DIRS = (closed,)
os.environ["M17LINK_RUN_DIR"] = shared
try:
    portlock.take_port("/dev/ttyFAKE0")
except DeviceBusy as e:
    print("refused", e)
else:
    print("took")
"""


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() != 0, reason="needs root, to become another user")
def test_a_directory_that_we_may_not_look_into_counts_as_held(tmp_path):
    """S1-11 as it was seen: isdir() says no for a directory below one that another user keeps to itself."""
    private, shared = tmp_path / "private", tmp_path / "shared"
    closed = private / "run"
    closed.mkdir(parents=True)
    shared.mkdir()
    shared.chmod(0o777)
    for d in (tmp_path, *tmp_path.parents):                        # nobody may walk to it, except into `private`
        if d == d.parent:
            break
        os.chmod(d, os.stat(d).st_mode | 0o011)
    private.chmod(0o700)
    r = subprocess.run([sys.executable, "-c", AS_NOBODY, str(closed), str(shared)], capture_output=True, text=True,
                       env=env(), timeout=30)
    assert r.stdout.startswith("refused") and str(closed) in r.stdout, r
    assert holder(lock_path(str(shared), KEY)) is None


# ---- the SDK's own serial transport and commands ----------------------------------------------------------------------
@pytest.fixture
def cable():
    main, far = os.openpty()
    os.set_blocking(main, False)
    yield main, os.ttyname(far)
    os.close(main)
    os.close(far)


def written(fd) -> int:
    try:
        return len(os.read(fd, 4096))
    except BlockingIOError:
        return 0


COMMANDS = {"data_only": ["-m", "m17link.data_only", "--port", "PORT", "--own", "SIM3", "receive", "OUT"],
            "webstatus": ["-m", "m17link.webstatus", "--kiss", "PORT", "--port", "0"],
            "data_session": ["-c", "import sys; from m17link.data_session import DataOnlySession as S; import time; "
                             "s = S(); s.connect(sys.argv[1], 'SIM3'); time.sleep(3); print(s.snapshot())", "PORT"],
            "file_session": ["-c", "import sys; from m17link.file_session import FileTransferSession as S; import time; "
                             "s = S(); s.connect(sys.argv[1], 'SIM3'); time.sleep(3); print(s.snapshot())", "PORT"],
            "messenger": ["-c", "import sys; from m17link.messenger import Messenger as M; "
                          "from m17link.transport import SerialTransport as T; m = M('SIM3'); m.connect(T(sys.argv[1])); print(m.conn, m.last_error)", "PORT"]}


@pytest.mark.parametrize("name", sorted(COMMANDS))
@pytest.mark.parametrize("where", ["shared", "phase10"])
def test_no_sdk_command_opens_a_port_that_another_program_holds(name, where, dirs, cable, held_by_another, tmp_path):
    main, port = cable
    d = dirs[0] if where == "shared" else dirs[2]
    other = held_by_another(d, key_for(port))
    code = ("import runpy, sys\nfrom m17link import portlock\n"
            f"portlock.GATEWAY_LOCK_DIRS = {tuple(dirs[1:])!r}\n")
    args = [str(tmp_path / "out") if a == "OUT" else port if a == "PORT" else a for a in COMMANDS[name]]
    if args[0] == "-m":
        code += f"sys.argv = {[args[1], *args[2:]]!r}\nrunpy.run_module({args[1]!r}, run_name='__main__')\n"
        run = [sys.executable, "-c", code]
    else:
        run = [sys.executable, "-c", code + args[1], *args[2:]]
    r = subprocess.run(run, capture_output=True, text=True, timeout=40, env=env())
    assert written(main) == 0, r
    assert "in use" in r.stdout + r.stderr and str(other.pid) in r.stdout + r.stderr, r


class FakeSerial:
    fail_close = False

    def __init__(self, *a, **k):
        pass

    def open(self):
        pass

    def close(self):
        if FakeSerial.fail_close:
            raise OSError("injected")


@pytest.fixture
def fake_serial(monkeypatch):
    serial = pytest.importorskip("serial")
    monkeypatch.setattr(serial, "Serial", FakeSerial)
    monkeypatch.setattr(FakeSerial, "fail_close", False)


def test_the_transport_holds_the_locks_while_the_port_is_open(dirs, fake_serial):
    a, b = SerialTransport(PORT), SerialTransport(PORT)
    a.open()
    assert free(dirs) == [False] * 3
    b.open()                                                     # one process per port, not one object
    a.close()
    assert free(dirs) == [False] * 3
    b.close()
    assert free(dirs) == [True] * 3


def test_a_lease_holder_opens_its_own_port_and_keeps_its_lock(dirs, fake_serial):
    with lease.hold_port(PORT, "updater", "u", run_dir=dirs[0]):
        t = SerialTransport(PORT)
        t.open()
        t.close()
        assert holder(lock_path(dirs[0], KEY)) is not None and free(dirs[1:]) == [True, True]


def test_a_close_that_fails_keeps_the_port_locked(dirs, fake_serial, monkeypatch):
    t = SerialTransport(PORT)
    t.open()
    monkeypatch.setattr(FakeSerial, "fail_close", True)
    with pytest.raises(OSError):
        t.close()
    assert free(dirs) == [False] * 3
    monkeypatch.setattr(FakeSerial, "fail_close", False)
    portlock.give_port(t._locked)                                # this test's own clean-up


def test_one_refused_directory_leaves_the_others_free(dirs, fake_serial, held_by_another):
    held_by_another(dirs[2])
    with pytest.raises(TransportError, match="in use"):
        SerialTransport(PORT).open()
    assert free(dirs[:2]) == [True, True]


def test_the_spellings_of_a_windows_port_are_one_cable():
    assert {portlock.port_key(p) for p in ("COM5", "com5", "\\\\.\\COM5")} == {"COM5"}


# ---- a connection that fails leaves neither the port open nor the registry claimed ------------------------------------
class Silent:
    """A port that opens and never answers."""
    is_open = False

    def __init__(self, order):
        self.order = order

    def open(self):
        self.is_open = True

    def close(self):
        if self.is_open:
            self.order.append("closed")
        self.is_open = False

    def write(self, data):
        pass

    def read(self, timeout):
        time.sleep(min(timeout, 0.01))
        return b""

    def describe(self):
        return "silent"


class Registry:
    def __init__(self, order):
        self.order = order

    def claim(self, port, owner, shared=False):
        self.order.append("claimed")

    def release(self, port, owner):
        self.order.append("released")


def connect(kind, order):
    t = Silent(order)
    if kind == "data":
        from m17link.data_session import DataOnlySession, SimOptions
        s = DataOnlySession(registry=Registry(order))
        s._do_connect("/dev/ttyFAKE0", "SIM3", 0, SimOptions(), lambda: t)
    else:
        from m17link.file_session import FileTransferSession
        s = FileTransferSession(registry=Registry(order))
        s._do_connect("/dev/ttyFAKE0", "SIM3", 0, "stream", "auto", 1.0, 0.0, 1, lambda: t)
    return s, t


@pytest.mark.parametrize("kind", ["data", "file"])
def test_a_silent_radio_leaves_the_port_closed_before_it_is_given_up(kind):
    order = []
    s, t = connect(kind, order)
    assert "cannot connect" in s.last_error and not t.is_open
    assert order[-2:] == ["closed", "released"], order


@pytest.mark.parametrize("kind", ["data", "file"])
def test_a_failure_after_the_radio_answered_closes_the_port_too(kind, monkeypatch):
    from m17link.client import KissClient
    from m17link.data_only import DataOnly
    from unittest.mock import MagicMock

    def boom(self):
        raise RuntimeError("injected")
    monkeypatch.setattr(KissClient, "get_info", lambda self, *a, **k: MagicMock(capabilities=-1))
    monkeypatch.setattr(DataOnly, "open", boom)
    order = []
    s, t = connect(kind, order)
    assert "injected" in s.last_error and not t.is_open and order[-2:] == ["closed", "released"], order


# ---- the vehicle gateway's own folders -------------------------------------------------------------------------------
def test_the_gateway_names_the_folder_it_cannot_lock_and_logs_the_absent_one(make_cfg, tmp_path, monkeypatch):
    from m17link_vgw.radio import devlocks
    (tmp_path / "file").write_text("")
    bad, absent = str(tmp_path / "file"), str(tmp_path / "absent")
    cfg = make_cfg("folders", radio={"backend": "dm32", "extra_lock_dirs": [absent, bad],
                                     "dm32": {"port": PORT, "lock_dir": str(tmp_path / "run")}})
    logged = []
    monkeypatch.setattr(devlocks.log, "warning", lambda msg, *a: logged.append(msg % a))
    claim = devlocks.Claim(cfg)
    reason = claim.take()
    assert bad in reason and claim.held == [] and any(f"{absent} does not exist" in x for x in logged)
