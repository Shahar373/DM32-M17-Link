# SPDX-License-Identifier: MIT
"""One program that wants the radio's serial port, in a process of its own: `participants.py NAME PORT SHARED PHASE10`.

It uses that program's own code to lock and open, prints one JSON line (`held` or `busy`) and keeps the port until it is
killed or its stdin closes. SHARED is $M17LINK_RUN_DIR (every program), PHASE10 the Phase 10 gateway's own folder."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for _p in ("host/sdk/python", "gateway/vgw", "gateway", "tools/diagnostics", "studio", "updater"):
    sys.path.insert(0, str(ROOT / _p))


def lease(port, shared, phase10):
    """m17link.lease.hold_port, S4's helper. It takes one folder, so the second one is a second hold."""
    from m17link import lease as L
    keep = []
    for d in (shared, phase10):
        c = L.hold_port(port, "manual", "test", run_dir=d, wait_s=0)
        c.__enter__()
        keep.append(c)
    return keep


def phase10(port, shared, phase10):
    from m17link_gateway.radio import ExclusiveSerialTransport
    t = ExclusiveSerialTransport(port, lock_dir=phase10)
    t.open()
    return t


def diagnostics(port, shared, phase10):
    import port_lock
    port_lock.GATEWAY_LOCK_DIRS = (shared, phase10)
    t = port_lock.LockedSerial(port)
    t.open()
    return t


def cps(port, shared, phase10):
    """S2: SerialLease, direct mode."""
    from m17link.domain import lease as L
    L.KNOWN_LOCK_DIRS = (shared, phase10)
    return L.SerialLease(port, "test").acquire()


def studio(port, shared, phase10):
    """S2: the registry through which every Studio tab claims its port."""
    from m17link.domain import lease as L
    L.KNOWN_LOCK_DIRS = (shared, phase10)
    from m17link_studio.port_guard import GuardedRegistry
    r = GuardedRegistry()
    r.claim(port, "tab")
    return r


def updater(port, shared, phase10):
    """S1: LocalLease as the product makes it, without arguments (S8-30). Only where the gateways' folders are is replaced."""
    from m17link import portlock
    portlock.GATEWAY_LOCK_DIRS = (shared, phase10)
    from m17link_updater.lease import LocalLease
    return LocalLease().acquire(port, "test")


def updater_own_default(port, shared, phase10):
    """The same, started by a user whose own default folder is another one than the gateway's."""
    os.environ["M17LINK_RUN_DIR"] = shared + "-of-the-user"
    return updater(port, shared, phase10)


def cps_managed(port, shared, phase10):
    """S2: gateway_port, the whole managed hand-over against the running gateway (contract C3, revision 2 and newer)."""
    from m17link.domain import lease as L
    h = L.GatewayHandover(L.http_transport(os.environ["FP31_GATEWAY"], os.environ["FP31_TOKEN"]))
    c = L.gateway_port(h, "cps", "test", state_dir=os.path.join(shared, "cps"), expected_port=port)
    held = c.__enter__()
    held.confirm()
    return c


def updater_managed(port, shared, phase10):
    """S1: GatewayLease against the running gateway."""
    from m17link_updater import lease as L
    return L.GatewayLease(L.GatewayClient(os.environ["FP31_GATEWAY"], os.environ["FP31_TOKEN"]), os.path.dirname(shared)).acquire(port, "test")


MANAGED = {"cps_managed": "cps", "updater_managed": "updater"}

NEEDS = {"lease": "host/sdk/python/m17link/lease.py", "phase10": "gateway/m17link_gateway/radio.py",
         "diagnostics": "tools/diagnostics/port_lock.py", "cps": "host/sdk/python/m17link/domain/lease.py",
         "studio": "studio/m17link_studio/port_guard.py", "updater": "updater/m17link_updater/lease.py",
         "updater_own_default": "updater/m17link_updater/lease.py"}


def present() -> list[str]:
    return [n for n, f in NEEDS.items() if (ROOT / f).is_file()]


def main() -> None:
    name, port, *dirs = sys.argv[1:]
    try:
        keep = globals()[name](port, *dirs)
    except Exception as e:  # noqa: BLE001  the refusal is the result; the test looks at its words
        print(json.dumps({"busy": f"{type(e).__name__}: {e}"}), flush=True)
        return
    print(json.dumps({"held": os.getpid()}), flush=True)
    sys.stdin.read()
    if name == "cps_managed":
        keep.__exit__(None, None, None)
    elif name == "updater_managed":
        assert keep.release() == "restored"


if __name__ == "__main__":
    main()
