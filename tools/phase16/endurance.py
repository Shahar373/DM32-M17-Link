#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Integrated endurance run (Phase 16H): Gateway + Station Map + Home Station demos together, OFFLINE and SIMULATED.

The three applications are started exactly as tools/demo/launch_demo.py starts them (separate processes, temporary
data folders, loopback only). For the whole run:
  * every --poll seconds the harness reads each application's API like a dashboard would (latency, errors);
  * every --sample seconds it reads each process from outside through /proc: resident memory, threads, open files,
    CPU time, and the size of each data folder.
At the end it reports memory growth (first versus last tenth of the run, and a least-squares slope over the second
half), API latency percentiles and every error. One JSON and one Markdown file.

The numbers describe the machine it ran on. In a development container they are NOT Raspberry Pi numbers; the
24-hour run on a Pi is tools/phase16/pi_endurance_24h.sh.

  python tools/phase16/endurance.py --minutes 60 --out DIR
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "demo"))
import launch_demo as LD  # noqa: E402


def proc(pid: int) -> dict | None:
    try:
        st = open(f"/proc/{pid}/status").read()
        stat = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
    except OSError:
        return None
    kv = {line.split(":")[0]: line.split(":", 1)[1].strip() for line in st.splitlines() if ":" in line}
    tck = os.sysconf("SC_CLK_TCK")
    try:
        fds = len(os.listdir(f"/proc/{pid}/fd"))
    except OSError:
        fds = None
    return {"rss_kb": int(kv.get("VmRSS", "0 kB").split()[0]), "hwm_kb": int(kv.get("VmHWM", "0 kB").split()[0]),
            "threads": int(kv.get("Threads", 0)), "fds": fds, "cpu_s": (int(stat[11]) + int(stat[12])) / tck}


def dsize(path: str) -> int:
    total = 0
    for d, _, names in os.walk(path):
        for n in names:
            try:
                total += os.path.getsize(os.path.join(d, n))
            except OSError:
                pass
    return total


def get(url: str, token: str | None = None) -> tuple[int, float]:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if token else {})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            r.read()
            code = r.status
    except urllib.error.HTTPError as e:
        code = e.code
    except (urllib.error.URLError, OSError):
        code = 0
    return code, (time.perf_counter() - t0) * 1000


def slope(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3:
        return None
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else None


def pct(v: list[float], q: float) -> float | None:
    if not v:
        return None
    v = sorted(v)
    return round(v[min(len(v) - 1, int(q * len(v)))], 2)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--minutes", type=float, default=60)
    ap.add_argument("--poll", type=float, default=5)
    ap.add_argument("--sample", type=float, default=30)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ports", default="18017,18417,18020")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="m17link-endurance-")
    gp, mp, hp = (int(x) for x in a.ports.split(","))
    ports = {"gateway": gp, "map": mp, "home": hp}
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(os.path.join(ROOT, p) for p in LD.PATHS)
    env["M17LINK_RUN_DIR"] = os.path.join(tmp, "run")
    table = LD.apps(tmp, "en", ports)
    procs = {}
    for name, (cmd, url) in table.items():
        log = open(os.path.join(tmp, f"{name}.log"), "w")
        procs[name] = (subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT), url, log)
    t_up = time.time() + 90
    while time.time() < t_up and not all(LD.answers(u) for _, u, _ in procs.values()):
        time.sleep(0.5)
    gtok = open(os.path.join(tmp, "gateway-admin.token")).read().strip()
    htok = open(os.path.join(tmp, "home", "demo-admin.token")).read().strip()
    probes = {"gateway": (f"http://127.0.0.1:{gp}/api/v1/status", gtok),
              "gateway_msgs": (f"http://127.0.0.1:{gp}/api/v1/messages?limit=50", gtok),
              "map": (f"http://127.0.0.1:{mp}/api/v1/stations", None),
              "home": (f"http://127.0.0.1:{hp}/api/v1/stations", htok),
              "home_msgs": (f"http://127.0.0.1:{hp}/api/v1/messages?limit=50", htok)}
    lat = {k: [] for k in probes}
    errors: list[dict] = []
    samples: list[dict] = []
    t0 = time.time()
    end = t0 + a.minutes * 60
    next_s = t0
    deaths = []
    try:
        while time.time() < end:
            now = time.time()
            for k, (u, tok) in probes.items():
                code, ms = get(u, tok)
                if code == 200:
                    lat[k].append(ms)
                else:
                    errors.append({"t": round(now - t0, 1), "probe": k, "code": code})
            if now >= next_s:
                row = {"t": round(now - t0, 1)}
                for name, (p, _, _) in procs.items():
                    row[name] = proc(p.pid)
                    row[name + "_data"] = dsize(os.path.join(tmp, name))
                    if p.poll() is not None and name not in deaths:
                        deaths.append(name)
                samples.append(row)
                next_s += a.sample
            time.sleep(max(0.0, a.poll - (time.time() - now)))
    finally:
        for p, _, log in procs.values():
            if p.poll() is None:
                p.terminate()
        for p, _, log in procs.values():
            try:
                p.wait(15)
            except subprocess.TimeoutExpired:
                p.kill()
            log.close()
    dur = time.time() - t0
    res = {"what": "Phase 16 integrated endurance run (SIMULATED, offline)", "minutes": round(dur / 60, 2),
           "machine": {"platform": platform.platform(), "python": platform.python_version(),
                       "cpus": os.cpu_count(), "note": "development machine: NOT Raspberry Pi numbers"},
           "errors": errors, "exited_early": deaths, "processes": {}, "latency_ms": {}}
    n = len(samples)
    tenth = max(1, n // 10)
    for name in procs:
        rows = [(s["t"], s[name]) for s in samples if s.get(name)]
        if not rows:
            continue
        rss = [r["rss_kb"] for _, r in rows]
        half = rows[len(rows) // 2:]
        sl = slope([t / 3600 for t, _ in half], [r["rss_kb"] for _, r in half])
        res["processes"][name] = {
            "rss_kb_first": round(statistics.fmean(rss[:tenth])), "rss_kb_last": round(statistics.fmean(rss[-tenth:])),
            "rss_kb_max": max(rss), "rss_slope_kb_per_hour_second_half": round(sl, 1) if sl is not None else None,
            "threads_first": rows[0][1]["threads"], "threads_last": rows[-1][1]["threads"],
            "fds_first": rows[0][1]["fds"], "fds_last": rows[-1][1]["fds"],
            "cpu_s": round(rows[-1][1]["cpu_s"], 1),
            "cpu_pct_avg": round(100 * rows[-1][1]["cpu_s"] / max(1.0, rows[-1][0]), 2),
            "data_bytes_first": samples[0].get(name + "_data"), "data_bytes_last": samples[-1].get(name + "_data")}
    for k, v in lat.items():
        res["latency_ms"][k] = {"n": len(v), "p50": pct(v, 0.5), "p95": pct(v, 0.95), "p99": pct(v, 0.99),
                                "max": round(max(v), 2) if v else None}
    res["samples"] = samples
    with open(os.path.join(a.out, "endurance.json"), "w") as f:
        json.dump(res, f, indent=1)
    md = [f"# Integrated endurance run ({res['minutes']} min, SIMULATED)", "",
          f"Machine: {res['machine']['platform']}, {res['machine']['cpus']} CPUs, Python {res['machine']['python']}. "
          "**Development machine: not Raspberry Pi numbers.**", "",
          "| Process | RSS first (KB) | RSS last (KB) | RSS max (KB) | slope 2nd half (KB/h) | threads | fds | CPU avg % | data first → last (B) |",
          "|---|---|---|---|---|---|---|---|---|"]
    for name, p in res["processes"].items():
        md.append(f"| {name} | {p['rss_kb_first']} | {p['rss_kb_last']} | {p['rss_kb_max']} | "
                  f"{p['rss_slope_kb_per_hour_second_half']} | {p['threads_first']} → {p['threads_last']} | "
                  f"{p['fds_first']} → {p['fds_last']} | {p['cpu_pct_avg']} | {p['data_bytes_first']} → "
                  f"{p['data_bytes_last']} |")
    md += ["", "| API probe | n | p50 ms | p95 ms | p99 ms | max ms |", "|---|---|---|---|---|---|"]
    for k, v in res["latency_ms"].items():
        md.append(f"| {k} | {v['n']} | {v['p50']} | {v['p95']} | {v['p99']} | {v['max']} |")
    md += ["", f"Errors: {len(errors)}. Processes that exited early: {', '.join(deaths) or 'none'}."]
    open(os.path.join(a.out, "endurance.md"), "w").write("\n".join(md) + "\n")
    print("\n".join(md))
    return 0 if not deaths else 1


if __name__ == "__main__":
    sys.exit(main())
