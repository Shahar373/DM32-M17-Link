# SPDX-License-Identifier: MIT
"""Phase 16.2 (K11): Studio's application lifecycle (studio/m17link_studio/services.py), without Qt.

Real processes on loopback: the Station Map, Gateway and Home Station demos (SIMULATION). Covered: the integrated
simulation, health-checked states, an instance already running (used, never stopped), a port taken by another
program, a stale process record, an unexpected exit, a start timeout, a missing dependency, configuration required,
browser failure, the support report (tokens removed), and that nothing Studio did not start is ever terminated."""
import json
import os
import socket
import subprocess
import sys
import time
import zipfile

import pytest

from .conftest import ROOT

sys.path.insert(0, os.path.join(ROOT, "studio"))
from m17link_studio import services as SV  # noqa: E402


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setenv("M17LINK_STUDIO_DATA", str(tmp_path))
    return str(tmp_path)


def _ports():
    return {k: {"port": SV.free_port()} for k in SV.START_ORDER}


def test_integrated_simulation_starts_answers_and_stops(base):
    m = SV.ServiceManager(base, settings=_ports())
    try:
        st = m.start_simulation()
        assert all(s.state in (SV.STARTING, SV.RUNNING) for s in st.values()), {k: s.detail for k, s in st.items()}
        assert m.wait_until(SV.START_ORDER, timeout=120), m.snapshot()
        snap = m.snapshot()
        for k in SV.START_ORDER:
            assert snap[k]["state"] == SV.RUNNING and snap[k]["owned"] and snap[k]["simulated"]
            assert snap[k]["version"]
            assert os.path.isfile(m.services[k].record_path)
        assert "#token=m17hs_" in m.services["home"].page_url()       # one click opens the dashboard
        assert "#token=m17gw_" in m.services["gateway"].page_url()
        assert m.services["map"].page_url().endswith("/")
        pids = [m.services[k].proc.pid for k in SV.START_ORDER]
    finally:
        m.shutdown()
    snap = m.snapshot()
    assert all(snap[k]["state"] == SV.STOPPED for k in SV.START_ORDER), snap
    assert not any(SV.pid_alive(p) for p in pids)
    assert not any(os.path.exists(m.services[k].record_path) for k in SV.START_ORDER)


def _external_map(base, port):
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(os.path.join(ROOT, p) for p in SV.APP_PATHS))
    p = subprocess.Popen([sys.executable, "-m", "m17link_station_map", "demo", "--demo", "--host", "127.0.0.1",
                          "--port", str(port), "--data-dir", os.path.join(base, "ext")], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.time() + 60
    while time.time() < end and SV.http_json(f"http://127.0.0.1:{port}/api/v1/health")[0] != 200:
        time.sleep(0.3)
    return p


def test_existing_instance_is_used_and_never_stopped(base):
    port = SV.free_port()
    ext = _external_map(base, port)
    try:
        m = SV.ServiceManager(base, settings={"map": {"port": port}})
        st = m.start("map")
        assert st.state == SV.CONNECTED and not st.owned and m.services["map"].proc is None
        m.stop("map")
        m.shutdown()
        assert ext.poll() is None and SV.http_json(f"http://127.0.0.1:{port}/api/v1/health")[0] == 200
        assert m.poll_all()["map"]["state"] == SV.CONNECTED
    finally:
        ext.terminate()
        ext.wait(15)


def test_port_taken_by_another_program(base):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)
    port = srv.getsockname()[1]
    try:
        real = SV.ServiceManager(base, mode="real", settings={"map": {"port": port}})
        st = real.start("map")
        assert st.state == SV.ERROR and "another program" in st.detail and real.services["map"].proc is None
        sim = SV.ServiceManager(base, settings={"map": {"port": port}})
        st = sim.start("map")                  # simulation: another free port is chosen
        assert st.state == SV.STARTING and sim.services["map"].port != port
        assert sim.wait_until(["map"], timeout=60)
        sim.shutdown()
    finally:
        srv.close()


def test_stale_process_record_is_removed(base):
    run = os.path.join(base, "run")
    os.makedirs(run)
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    with open(os.path.join(run, "map.owner.json"), "w") as f:
        json.dump({"pid": p.pid, "port": 1, "owner": "m17link-studio"}, f)
    m = SV.ServiceManager(base)
    assert not os.path.exists(os.path.join(run, "map.owner.json"))
    assert "stale" in m.services["map"].status.detail


def test_live_record_of_another_session_is_never_terminated(base):
    run = os.path.join(base, "run")
    os.makedirs(run)
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        with open(os.path.join(run, "map.owner.json"), "w") as f:
            json.dump({"pid": other.pid, "port": SV.free_port(), "owner": "m17link-studio"}, f)
        m = SV.ServiceManager(base)
        assert m.services["map"].previous_record["pid"] == other.pid
        m.stop("map")
        m.shutdown()
        assert other.poll() is None              # not started by this Studio: left alone
    finally:
        other.kill()
        other.wait()


def test_unexpected_exit_is_an_error_with_the_log(base):
    m = SV.ServiceManager(base, settings={"map": {"port": SV.free_port()}})
    m.start("map")
    assert m.wait_until(["map"], timeout=60)
    m.services["map"].proc.kill()
    m.services["map"].proc.wait()
    st = m.services["map"].poll()
    assert st.state == SV.ERROR and "exited unexpectedly" in st.detail
    assert not os.path.exists(m.services["map"].record_path)


def _fake_spec(module, port):
    return SV.ServiceSpec("fake", "Fake", module, port, "Fake", "/health", True, lambda s: [], lambda s: [])


def test_start_timeout_stops_the_process(base, tmp_path, monkeypatch):
    mod = tmp_path / "mods"
    mod.mkdir()
    (mod / "m17_sleeper.py").write_text("import time\ntime.sleep(120)\n")
    monkeypatch.syspath_prepend(str(mod))
    monkeypatch.setenv("PYTHONPATH", str(mod))
    monkeypatch.setattr(SV, "ROOT", str(tmp_path))       # the app folders are not needed for this module
    s = SV.ManagedService(_fake_spec("m17_sleeper", SV.free_port()), base)
    s.missing_dependencies = lambda: []
    s.START_TIMEOUT_S = 1.5
    assert s.start().state == SV.STARTING
    proc = s.proc
    time.sleep(2)
    st = s.poll()
    assert st.state == SV.ERROR and "did not answer" in st.detail
    time.sleep(0.5)
    assert proc.poll() is not None                      # stopped and reaped (portable: no ps on Windows)
    assert not SV.pid_alive(proc.pid) or not sys.platform.startswith("win")


def test_missing_dependency_is_unavailable(base):
    s = SV.ManagedService(_fake_spec("m17link_no_such_module", SV.free_port()), base)
    st = s.start()
    assert st.state == SV.UNAVAILABLE and "m17link_no_such_module" in st.detail and s.proc is None


def test_real_mode_pi_services_need_an_address_or_configuration(base):
    m = SV.ServiceManager(base, mode="real", settings={"home": {"port": SV.free_port()},
                                                       "gateway": {"port": SV.free_port()}})
    assert m.start("home").state == SV.CONFIG_REQUIRED
    assert m.start("gateway").state == SV.CONFIG_REQUIRED
    assert m.poll_all()["home"]["state"] == SV.CONFIG_REQUIRED
    m.services["home"].remote_url = f"http://127.0.0.1:{SV.free_port()}"    # an address, nothing answering
    m.services["home"]._set(SV.STOPPED)
    assert m.services["home"].start().state == SV.STOPPED and m.services["home"].proc is None


def test_browser_failure_returns_the_address(base):
    m = SV.ServiceManager(base)
    ok, url = m.services["map"].open_page(opener=lambda u: False)
    assert not ok and url.startswith("http://127.0.0.1:")

    def boom(_u):
        raise RuntimeError("no display")
    assert m.services["map"].open_page(opener=boom)[0] is False


def test_support_report_has_no_tokens(base):
    m = SV.ServiceManager(base)
    os.makedirs(os.path.join(base, "logs"))
    with open(m.services["gateway"].log_path, "w") as f:
        f.write("open http://127.0.0.1:8017/#token=m17gw_abcd1234_SECRETSECRETSECRET\n"
                "Authorization: Bearer m17hs_ab12cd34_ANOTHERSECRET\n")
    p = m.support_report()
    with zipfile.ZipFile(p) as z:
        names = z.namelist()
        log = z.read("logs/gateway.log").decode()
        rep = json.loads(z.read("report.json"))
    assert "report.json" in names and "SECRET" not in log and "[redacted]" in log
    assert set(rep["services"]) == set(SV.START_ORDER)


def test_dependencies_found_in_the_checkout_without_sys_path(base, monkeypatch):
    """Studio started from a plain checkout has only studio/ on sys.path; the children get the app folders on
    PYTHONPATH, so the check must look there too (found by the Phase 16.2 gallery run)."""
    monkeypatch.setattr(sys, "path", [p for p in sys.path if not p.startswith(ROOT) or p.endswith("studio")])
    for mod in ("m17link_station_map", "m17link_home", "m17link_gateway"):
        sys.modules.pop(mod, None)
    m = SV.ServiceManager(base)
    assert {k: s.missing_dependencies() for k, s in m.services.items()} == {"map": [], "gateway": [], "home": []}


def test_port_in_use_when_listener_never_accepts(base):
    """Windows refuses connections to a full backlog: the bind probe still sees the port taken."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    held = []
    for _ in range(3):                        # fill the backlog; on Windows the extra connects time out: fine
        c = socket.socket()
        c.settimeout(0.5)
        try:
            c.connect(("127.0.0.1", port))
        except OSError:
            pass
        held.append(c)
    try:
        assert SV.port_in_use(port)
    finally:
        for h in held:
            h.close()
        srv.close()
