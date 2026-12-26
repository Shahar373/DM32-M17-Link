# SPDX-License-Identifier: MIT
"""The four location switches of the vehicle gateway for a long time (contract C13, docs/fp31/LOCATION_POLICY.md). SIMULATION, HOST.

    python tools/fp31/location_run.py --minutes 30 --out location.json

One simulated gateway that already holds old points, as after an upgrade, goes through all 16 combinations again and again, in a mixed order. In
each it is asked for its views, its files and its event stream, and its database is read. Now and then it is killed with SIGKILL and started
again. Expected: only the old points and those that arrived while storing was on are on disk; no coordinate where a switch forbids it, and one
where it is allowed, so that an empty answer cannot pass for a correct one; every old row is unchanged at the end."""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import os
import random
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

USES = ("local_display", "store_history", "external_sharing", "export_coordinates")
KEYS = {"lat", "lon", "latitude", "longitude"}
COLS = "id, station_id, lat, lon, fix_time, rx_time"
OLD_DAYS = 400
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # 127.0.0.1 only, whatever the machine's proxy is


def coordinate(o) -> bool:
    if isinstance(o, dict):
        return any(k in KEYS and isinstance(v, (int, float)) for k, v in o.items()) or any(map(coordinate, o.values()))
    return isinstance(o, list) and any(map(coordinate, o))


class Gateway:
    def __init__(self, work):
        self.data, self.log, self.p = os.path.join(work, "data"), open(os.path.join(work, "gateway.log"), "ab"), None
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]

    def ask(self, method, path, body=None):
        """-> (status, headers, bytes)"""
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method, data=None if body is None else json.dumps(body).encode(),
                                   headers={"Content-Type": "application/json"} if body is not None else {})
        try:
            with OPENER.open(r, timeout=20) as a:
                return a.status, a.headers, a.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def json(self, path):
        code, _, b = self.ask("GET", path)
        if code != 200:
            raise RuntimeError(f"{path}: {code} {b[:200]!r}")
        return json.loads(b)

    def start(self):
        self.p = subprocess.Popen([sys.executable, "-m", "m17link_vgw", "sim", "--data", self.data, "--port", str(self.port), "--time-scale", "10"],
                                  stdout=self.log, stderr=subprocess.STDOUT)
        end = time.monotonic() + 60
        while time.monotonic() < end:
            if self.p.poll() is not None:
                raise RuntimeError(f"the gateway ended with {self.p.returncode}")
            try:
                if self.ask("GET", "/api/v1/health")[0] == 200:
                    return
            except OSError:
                pass
            time.sleep(0.1)
        raise RuntimeError("not healthy within 60 s")

    def kill(self):
        if self.p and self.p.poll() is None:
            self.p.send_signal(signal.SIGKILL)
            self.p.wait()

    def stop(self):
        self.p.send_signal(signal.SIGTERM)
        try:
            return self.p.wait(30)
        except subprocess.TimeoutExpired:
            self.kill()
            return self.p.returncode

    def rows(self):
        con = sqlite3.connect(f"file:{self.data}/gateway.sqlite3?mode=ro", uri=True, timeout=20)
        try:
            return con.execute(f"SELECT {COLS} FROM positions ORDER BY id").fetchall()
        finally:
            con.close()


class Socket(threading.Thread):
    """The event stream. Each event with a coordinate is kept with its time."""

    def __init__(self, port):
        super().__init__(daemon=True)
        self.port, self.ended, self.events, self.seen = port, False, 0, []

    def run(self):
        from websockets.sync.client import connect
        while not self.ended:
            try:
                with connect(f"ws://127.0.0.1:{self.port}/api/v1/ws", open_timeout=5, proxy=None) as ws:
                    while not self.ended:
                        try:
                            ev = json.loads(ws.recv(timeout=1))
                        except TimeoutError:
                            continue
                        self.events += 1
                        if coordinate(ev):
                            self.seen.append(time.monotonic())
            except Exception:                   # noqa: BLE001 - the gateway is killed on purpose
                time.sleep(0.3)


def old_points(gw):
    """What an earlier version left: points stored without a question, 400 days old, and no trace of the switches."""
    gw.start()
    gw.ask("POST", "/api/v1/settings/location", {"switch": "store_history", "value": True, "confirm": True})
    end = time.monotonic() + 60
    while len(gw.rows()) < 10 and time.monotonic() < end:
        time.sleep(0.5)
    gw.stop()
    os.unlink(os.path.join(gw.data, "location_policy.json"))
    con = sqlite3.connect(f"{gw.data}/gateway.sqlite3")
    with con:
        con.execute("UPDATE positions SET rx_time = rx_time - ?, fix_time = fix_time - ?", (OLD_DAYS * 86400,) * 2)
        con.execute("DELETE FROM kv WHERE key LIKE 'location.%'")
    con.close()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--minutes", type=float, default=30)
    p.add_argument("--phase", type=float, default=6, help="seconds in each combination")
    p.add_argument("--kill-every", type=int, default=12, help="phases between two kills")
    p.add_argument("--seed", type=int, default=2026)
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)
    work = tempfile.mkdtemp(prefix="fp31-location-")
    gw = Gateway(work)
    rnd, wrong, seen, counts = random.Random(a.seed), [], {}, {"phases": 0, "switches": 0, "answers": 0, "kills": 0, "stored": 0, "withheld": 0, "refused": 0}
    combos_done, rc, sock = {}, None, None

    def bad(what, **kw):
        wrong.append({"at_s": round(time.monotonic() - t0, 1), "what": what, **kw})

    def note(name, had):
        seen.setdefault(name, [0, 0])[0 if had else 1] += 1

    t0 = time.monotonic()
    try:
        old_points(gw)
        old = gw.rows()
        digest = hashlib.sha256(repr(old).encode()).hexdigest()
        gw.start()
        st = gw.json("/api/v1/settings/location")
        in_file = st["external_sharing"]                      # written in the configuration (the simulator's says yes): an opt-in of its own
        if [st[k] for k in USES] != [True, False, in_file, False] or not st["notice"] or st["kept_points"] != len(old):
            bad("after the upgrade: display on, storing and export off, said once", got=st)
        now, sock = dict(zip(USES, (True, False, in_file, False))), Socket(gw.port)
        sock.start()
        order, t0 = [], time.monotonic()
        while time.monotonic() - t0 < a.minutes * 60:
            if not order:
                order = rnd.sample(list(itertools.product((True, False), repeat=4)), 16)
            want = dict(zip(USES, order.pop()))
            # storing goes off before anything else and comes on last, so the count below is of this phase alone
            for k in sorted(USES, key=lambda k: (k == "store_history") == want["store_history"]):
                if now[k] != want[k]:
                    code, _, b = gw.ask("POST", "/api/v1/settings/location", {"switch": k, "value": want[k], "confirm": True})
                    now[k] = want[k]
                    counts["switches"] += 1
                    if code != 200 or {u: json.loads(b).get(u) for u in USES} != now:
                        bad("one switch changes one thing", switch=k, code=code, got=b.decode()[:300])
            time.sleep(0.5)                                   # what was on its way when the switch went
            t_phase, before = time.monotonic(), gw.rows()
            time.sleep(a.phase)
            after = gw.rows()
            arrived = len(after) - len(before)
            counts["stored"] += arrived
            note("stored, storing " + ("on" if want["store_history"] else "off"), arrived > 0)
            if after[:len(before)] != before:
                bad("a stored point changed or went", before=len(before), after=len(after))
            if arrived and not want["store_history"]:
                bad("stored although storing is off", combination=want, points=arrived)
            sid = old[0][1]
            views = [f"/api/v1/{v}" for v in ("positions", "dashboard", f"tracks/{sid}", "stations", "status", "field", "gateway/position", "telemetry/field", "hddata")]
            for v in views:
                had = coordinate(gw.json(v))
                counts["answers"] += 1
                note(f"view {v[8:]}, display " + ("on" if want["local_display"] else "off"), had)
                if had and not want["local_display"]:
                    bad("a view shows a coordinate although display is off", route=v, combination=want)
            for fmt, ask in (("gpx", ""), ("geojson", ""), ("csv", "&include_positions=true")):      # GPX and GeoJSON are the asking (rule 7)
                code, h, b = gw.ask("GET", f"/api/v1/tracks/{sid}/export?fmt={fmt}{ask}")
                counts["answers"] += 1
                had = code == 200 and any(str(r[2])[:7].encode() in b for r in after if r[1] == sid)
                note(f"file {fmt}, export " + ("on" if want["export_coordinates"] else "off"), had)
                if want["export_coordinates"]:
                    if code != 200 or not had:
                        bad("an allowed export has no coordinate", fmt=fmt, code=code)
                elif had or code != (200 if fmt == "csv" else 409):
                    bad("export is off", fmt=fmt, code=code, coordinate=had)
                else:
                    counts["refused" if code == 409 else "withheld"] += 1
            events = [t for t in sock.seen if t_phase <= t]
            sock.seen.clear()
            note("event stream, display " + ("on" if want["local_display"] else "off"), bool(events))
            if events and not want["local_display"]:
                bad("the event stream carries a coordinate although display is off", events=len(events), combination=want)
            counts["phases"] += 1
            combos_done[tuple(want.values())] = combos_done.get(tuple(want.values()), 0) + 1
            if counts["phases"] % a.kill_every == 0:
                gw.kill()
                gw.start()
                counts["kills"] += 1
                now["external_sharing"] = in_file             # the only one that a restart takes from the configuration
                st = gw.json("/api/v1/settings/location")
                if {u: st[u] for u in USES} != now:
                    bad("after a kill: the choices stay, sharing returns to the file's value", expected=now, got=st)
        rc = gw.stop()
        end = gw.rows()
        same = hashlib.sha256(repr(end[:len(old)]).encode()).hexdigest() == digest
    except Exception as e:                       # noqa: BLE001 - goes into the report, which is then a failure
        bad("the run itself", error=f"{type(e).__name__}: {e}")
        old, end, same = [], [], False
    finally:
        if sock:
            sock.ended = True
        gw.kill()
    rep = {"label": "SIMULATION, HOST", "duration_s": round(time.monotonic() - t0, 1), "seed": a.seed, **counts, "combinations_seen": len(combos_done),
           "old_points": len(old), "old_points_unchanged": same, "points_at_end": len(end), "ws_events": sock.events if sock else 0,
           "with_and_without_a_coordinate": seen, "wrong_count": len(wrong), "wrong": wrong[:50], "clean_exit_code": rc, "work_dir": work}
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=1, ensure_ascii=False)
    print(json.dumps(rep, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
