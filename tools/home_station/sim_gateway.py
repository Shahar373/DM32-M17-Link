#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""A SIMULATED M17Link Gateway for Profile B development, tests and measurements.

It runs the real, unmodified gateway (m17link_gateway) with its built-in simulated radio and the mock Telegram API,
on a loopback port, through the same helper the gateway's own stress run uses (tools/gateway_stress.py). The
simulated stations send a message every --interval seconds. Nothing leaves this computer: no serial port, no radio,
no real Telegram.

  python3 tools/home_station/sim_gateway.py --data DIR --viewer-token-out FILE [--operator-token-out FILE]

It prints one line "READY <port>" when the API answers, then runs until SIGTERM/SIGINT.
"""
from __future__ import annotations

import argparse
import os
import signal
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "gateway"))
sys.path.insert(0, str(ROOT / "host" / "sdk" / "python"))

import gateway_stress as GS  # noqa: E402
from m17link_gateway import auth as A  # noqa: E402

TEXTS = ["SIMULATED check-in", "SIMULATED שלום מהתחנה", "SIMULATED battery fine", "SIMULATED on the way"]


def write_secret(path: str, value: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(value + "\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True)
    ap.add_argument("--viewer-token-out", required=True)
    ap.add_argument("--operator-token-out")
    ap.add_argument("--interval", type=float, default=5.0, help="seconds between simulated messages (0 = none)")
    ap.add_argument("--seconds", type=float, default=0)
    a = ap.parse_args(argv)
    os.makedirs(a.data, exist_ok=True)
    live = GS.Live(a.data, telegram=True)
    write_secret(a.viewer_token_out, A.create_token(live.gw.db, "home-station-viewer", "viewer"))
    if a.operator_token_out:
        write_secret(a.operator_token_out, A.create_token(live.gw.db, "home-station-operator", "operator"))
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    print(f"READY {live.port}", flush=True)
    end = time.time() + a.seconds if a.seconds else None
    i = 0
    while not stop.wait(a.interval if a.interval > 0 else 1.0):
        if end and time.time() > end:
            break
        if a.interval > 0:
            GS._station_send(live.gw, GS.STATIONS[i % len(GS.STATIONS)], f"{TEXTS[i % len(TEXTS)]} #{i}")
            i += 1
    live.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
