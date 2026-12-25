# SPDX-License-Identifier: MIT
"""One program at a time on the radio's serial port, over every program that opens one (contract C3).

Each is a process of its own and uses its own code. HOST / SIMULATION: a pseudo-terminal is the cable. The programs of
S1 and S2 take part as soon as their code is in the tree; `test_everybody_who_is_expected_takes_part` names who is missing."""
from __future__ import annotations

import os
import subprocess
import sys

import participants
import pytest
import rig

NAMES = participants.present()
# SDK commands and sessions that open the port without the lock: a finding for S4 (docs/fp31/OWNERSHIP_REVIEW.md). When one is fixed, its test says so.
OPEN = {"data_only": ["-m", "m17link.data_only", "--port", "PORT", "--own", "SIM3", "receive", os.devnull + "-none"],
        "webstatus": ["-m", "m17link.webstatus", "--kiss", "PORT", "--port", "0"],
        "data_session": ["-c", "import sys, time; from m17link.data_session import DataOnlySession; DataOnlySession().connect(sys.argv[1], 'SIM3'); time.sleep(20)", "PORT"],
        "file_session": ["-c", "import sys, time; from m17link.file_session import FileTransferSession; FileTransferSession().connect(sys.argv[1], 'SIM3'); time.sleep(20)", "PORT"]}


def test_everybody_who_is_expected_takes_part():
    """FP31_EXPECT names the programs that must be here (CI and the composite run set it): one that is missing is a failure, not a skip."""
    want = os.environ.get("FP31_EXPECT", "lease,phase10,diagnostics,cps,studio").split(",")
    assert not set(want) - set(NAMES)


@pytest.mark.parametrize("holder", NAMES)
def test_nobody_gets_a_held_port_and_a_killed_holder_leaves_it_free(holder, program, cable):
    first = program(holder)
    assert first.held, first.answer
    for other in NAMES:
        p = program(other)
        assert "in use" in p.answer.get("busy", ""), (other, p.answer)
        assert str(first.p.pid) in p.answer["busy"], (other, p.answer)              # it names the holder
        p.leave()
    assert cable.written == 0
    first.kill()                                                                     # SIGKILL: files stay, the locks go
    for other in NAMES:
        p = program(other)
        assert p.held, (other, p.answer)
        p.leave()


@pytest.mark.parametrize("name", NAMES)
def test_a_running_gateway_keeps_its_port(name, gateway, program):
    gateway.start().connected()
    p = program(name)
    assert "in use" in p.answer.get("busy", "") and str(gateway.p.pid) in p.answer["busy"], p.answer
    assert gateway.get("/status")["radio"]["state"] in ("connected", "rx")


def test_hand_over_kills_and_restarts(gateway, program, cable):
    """The whole life of a lease with every process dying once. Generations only grow, and an old one opens nothing."""
    gateway.start().connected()
    code, s = gateway.call("POST", "/radio/lease/release", {"owner": "updater", "purpose": "test"})
    assert (code, s["state"], s["port"], s["lock_dir"]) == (200, "released", cable.port, str(gateway.dirs[0]))
    g1 = s["generation"]
    holder = program("lease")
    assert holder.held
    assert gateway.lease("held")["held_by"]["pid"] == holder.p.pid

    gateway.kill()                                              # the gateway dies while another program has the cable
    before = cable.written
    gateway.start()
    s = gateway.lease("held")
    assert s["generation"] == g1 and s["held_by"]["pid"] == holder.p.pid
    assert gateway.call("POST", "/radio/lease/resume", {"generation": g1})[0] == 409
    assert cable.written == before                              # the new gateway wrote nothing into a port that is not its own

    holder.kill()                                               # the holder dies: what it did is unknown, so nothing resumes by itself
    gateway.lease("returned")
    gateway.kill()
    gateway.start()
    assert gateway.lease("returned")["generation"] == g1 and cable.written == before
    assert gateway.call("POST", "/radio/lease/resume", {"generation": g1 - 1})[0] == 409
    code, s = gateway.call("POST", "/radio/lease/resume", {"generation": g1})
    assert code == 200, s
    gateway.connected()
    assert gateway.get("/status")["radio"]["tx"]["armed"] is False
    assert "in use" in program("lease").answer["busy"]

    code, s = gateway.call("POST", "/radio/lease/release", {"owner": "cps", "purpose": "again"})
    assert code == 200 and s["generation"] > g1                 # never reused, also across two restarts
    assert gateway.call("POST", "/radio/lease/resume", {"generation": g1})[0] == 409
    assert gateway.call("POST", "/radio/lease/cancel", {"generation": s["generation"]})[0] == 200
    gateway.connected()


def test_a_gateway_killed_with_the_port_leaves_it_free(gateway, program):
    gateway.start().connected()
    gateway.kill()
    p = program("phase10")
    assert p.held, p.answer
    gateway.start()                                             # Phase 10 has the cable now: the vehicle gateway runs without its radio
    rig.time.sleep(2)
    assert gateway.get("/status")["radio"]["state"] not in ("connected", "rx")
    p.kill()
    gateway.connected()                                         # nobody had asked for a lease: it is its own port again


def test_a_lent_cable_and_the_phase_10_gateway(gateway, program, dirs):
    """Contract revision 2: the gateway names every folder to lock in, and the holder locks in all of them."""
    gateway.start().connected()
    code, s = gateway.call("POST", "/radio/lease/release", {"owner": "cps", "purpose": "test"})
    assert code == 200, s
    if gateway.revision() < 2:                                  # finding S4-1, as it is: such a gateway must refuse managed updates (C3, rule 2)
        assert "extra_lock_dirs" not in s
        return
    assert s["extra_lock_dirs"] == [str(dirs[1])]
    from m17link.lease import hold_port
    with hold_port(s["port"], "cps", "test", run_dir=s["lock_dir"], extra_lock_dirs=s["extra_lock_dirs"], generation=s["generation"]):
        gateway.lease("held")
        for other in NAMES:
            assert "in use" in program(other).answer.get("busy", ""), other
    gateway.lease("returned")
    assert gateway.call("POST", "/radio/lease/resume", {"generation": s["generation"]})[0] == 200
    gateway.connected()


@pytest.mark.parametrize("name", [m for m, needs in participants.MANAGED.items() if needs in NAMES] or ["nobody"])
def test_managed_clients_against_the_running_gateway(name, gateway, program, dirs):
    """The client's own hand-over code. An old gateway is refused before anything is asked of it; a killed client leaves `returned`."""
    if name == "nobody":                                        # neither S1's nor S2's client is merged yet: nothing is claimed
        assert not {"cps", "updater"} & set(NAMES)
        return
    gateway.start().connected()
    if gateway.revision() < 2:
        assert "gateway_too_old" in program(name, gateway.access()).answer["busy"] or "is needed" in program(name, gateway.access()).answer["busy"]
        assert gateway.lease()["state"] == "gateway"
        return
    p = program(name, gateway.access())
    assert p.held, p.answer
    s = gateway.lease("held")
    assert s["held_by"]["pid"] == p.p.pid
    for other in NAMES:
        assert "in use" in program(other).answer.get("busy", ""), other
    p.leave()                                                   # it closes, unlocks and resumes by its own code
    gateway.lease("gateway")
    gateway.connected()

    p = program(name, gateway.access())
    g2 = gateway.lease("held")["generation"]
    assert p.held and g2 > s["generation"]
    p.kill()
    gateway.lease("returned")
    gateway.kill()
    gateway.start()
    assert gateway.lease("returned")["generation"] == g2
    assert gateway.get("/status")["radio"]["state"] not in ("connected", "rx")

    gateway.kill()                                              # rule 1: a gateway that does not answer never means "the port is free"
    lost = program(name, gateway.access())
    assert not lost.held, lost.answer


@pytest.mark.parametrize("cmd", [["m17kiss.py", "--serial", "PORT", "info"], ["tnc_status.py", "--serial", "PORT"]])
def test_diagnostic_commands_lock_first(cmd, program, cable, dirs):
    run = [sys.executable, str(rig.ROOT / "tools/diagnostics" / cmd[0]), *[cable.port if a == "PORT" else a for a in cmd[1:]]]
    env = rig.environment(dirs[0])
    holder = program("lease")
    r = subprocess.run(run, env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 3 and str(holder.p.pid) in r.stderr and cable.written == 0, r
    holder.kill()
    cable.connect_radio()
    r = subprocess.run(run, env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and cable.written, r


@pytest.mark.parametrize("name", sorted(OPEN))
def test_sdk_commands_that_still_ignore_the_lock(name, program, cable, dirs):
    """A finding written down as it is, not a wish: the command writes into a port that another program holds."""
    assert program("lease").held
    p = subprocess.Popen([sys.executable, *[cable.port if a == "PORT" else a for a in OPEN[name]]],
                         env=rig.environment(dirs[0], "host/sdk/python"), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        rig.wait(lambda: cable.written or p.poll() is not None, "it writes or ends", 15)
        assert cable.written, f"{name} no longer writes into a held port? Then take it out of OPEN. {p.stdout.read()[-900:] if p.poll() is not None else ''}"
    finally:
        p.kill()
        p.communicate()
