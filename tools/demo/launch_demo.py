#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Start the three M17Link applications together, OFFLINE and SIMULATED (Phase 16F).

  Gateway        http://127.0.0.1:8017/   simulated radio, mock Telegram (nothing leaves the computer)
  Station Map    http://127.0.0.1:8417/   simulated network, synthetic stations and coordinates
  Home Station   http://127.0.0.1:8020/   simulated receiver; positions shown, with a link to the Station Map

Each application still runs on its own (see its README); this only starts the demos side by side in temporary data
folders. No radio, SDR, serial port or Telegram is opened, and nothing transmits.

  python tools/demo/launch_demo.py              start all three, Ctrl+C stops them
  python tools/demo/launch_demo.py --check      start, check that each answers, stop (exit 0 when all answered)
  python tools/demo/launch_demo.py --only map home
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PATHS = ["gateway", "home_station", "sdr", "station_map", os.path.join("host", "sdk", "python"), "tools"]


def apps(tmp: str, lang: str, ports: dict) -> dict:
    py = sys.executable
    return {
        "gateway": ([py, "-m", "m17link_gateway", "demo", "--port", str(ports["gateway"]), "--scenario",
                     "--data-dir", os.path.join(tmp, "gateway"), "--token-file",
                     os.path.join(tmp, "gateway-admin.token")], f"http://127.0.0.1:{ports['gateway']}/"),
        "map": ([py, "-m", "m17link_station_map", "demo", "--demo", "--port", str(ports["map"]), "--host",
                 "127.0.0.1", "--data-dir", os.path.join(tmp, "map")], f"http://127.0.0.1:{ports['map']}/"),
        "home": ([py, "-m", "m17link_home", "demo", "--port", str(ports["home"]), "--language", lang,
                  "--data-dir", os.path.join(tmp, "home"), "--station-map",
                  f"http://127.0.0.1:{ports['map']}/"], f"http://127.0.0.1:{ports['home']}/"),
    }


def answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", nargs="*", choices=["gateway", "map", "home"])
    ap.add_argument("--language", choices=["en", "he"], default="en")
    ap.add_argument("--check", action="store_true", help="start, check each answers, stop")
    ap.add_argument("--timeout", type=float, default=60)
    ap.add_argument("--gateway-port", type=int, default=8017)
    ap.add_argument("--map-port", type=int, default=8417)
    ap.add_argument("--home-port", type=int, default=8020)
    a = ap.parse_args()
    tmp = tempfile.mkdtemp(prefix="m17link-demo-")
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([os.path.join(ROOT, p) for p in PATHS] +
                                        ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    env["M17LINK_RUN_DIR"] = os.path.join(tmp, "run")
    ports = {"gateway": a.gateway_port, "map": a.map_port, "home": a.home_port}
    table = apps(tmp, a.language, ports)
    chosen = a.only or ["gateway", "map", "home"]
    procs = {}
    print(f"M17Link OFFLINE DEMO — everything is SIMULATED. Data: {tmp}")
    for name in chosen:
        cmd, url = table[name]
        log = open(os.path.join(tmp, f"{name}.log"), "w")
        procs[name] = (subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT), url, log)
    ok = {}
    t_end = time.time() + a.timeout
    while time.time() < t_end and len(ok) < len(procs):
        for name, (p, url, _) in procs.items():
            if name not in ok and (p.poll() is not None or answers(url)):
                ok[name] = p.poll() is None
        time.sleep(0.5)
    for name, (p, url, _) in procs.items():
        state = "ANSWERS" if ok.get(name) else ("EXITED" if p.poll() is not None else "NO ANSWER")
        print(f"  {name:8} {url:28} {state}   (log: {os.path.join(tmp, name + '.log')})")
        if state == "EXITED":                       # say why, so a CI log is enough to diagnose it
            try:
                with open(os.path.join(tmp, name + ".log"), encoding="utf-8", errors="replace") as f:
                    for ln in f.read().splitlines()[-8:]:
                        print(f"      | {ln}")
            except OSError:
                pass
    if not a.check:
        tok = os.path.join(tmp, "gateway-admin.token")
        print(f"  tokens: gateway {tok}, home {os.path.join(tmp, 'home', 'demo-admin.token')}")
        print("Press Ctrl+C to stop.")
        try:
            while all(p.poll() is None for p, _, _ in procs.values()):
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    for p, _, log in procs.values():
        if p.poll() is None:
            p.terminate()
    for p, _, log in procs.values():
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
        log.close()
    return 0 if all(ok.get(n) for n in procs) else 1


if __name__ == "__main__":
    sys.exit(main())
