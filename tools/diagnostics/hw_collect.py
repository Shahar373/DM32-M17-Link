#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""hw_collect: one-command, read-only collection of the Session 2 hardware readings (Windows 11, Python 3.12).

    py tools\\diagnostics\\hw_collect.py collect --port COM4 --client C:\\dm32\\RadioFoundry\\tools\\rfoundry_debug.py
                                          --label A --sha256 <image sha> [--reps 5 --interval 10]
    py tools\\diagnostics\\hw_collect.py compare results\\A_... results\\B_...      (A vs B, Markdown)

It runs RadioFoundry's debug client with an ALLOWLIST of read-only requests only:
version, tasks cpu, view --section (tasks, tasks_cpu, watchdog, m17link, m17_c16, m17_cal, air) and m17 bench
(the codec bench on the selected M17 channel, receive only). It never keys the transmitter, never flashes, never
writes settings, never passes --dangerous, never resets the radio: anything outside the allowlist is refused before
a process starts. Flashing an image stays a separate, manual, operator-approved step (NEXT_HARDWARE_TEST.md).

Output folder: one file per request, collect.json (commands, exit codes, times, SHA-256 of every file), stats.md
(timing statistics over the bench repetitions) and summary.md (tools/diagnostics/c1a_report.py over the files).
Exit status: 0 every request answered; 1 some request failed (the files say which); 2 bad input.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import re
import statistics
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from port_lock import PortHeld, client_keeps_the_lock, hold  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
VIEW_SECTIONS = ("tasks", "tasks_cpu", "watchdog", "m17link", "m17_c16", "m17_cal", "air")
FORBIDDEN_WORDS = {"--dangerous", "ptt", "key", "reset", "reboot", "radio", "mem", "pin", "reg", "hwopt", "write",
                   "set", "send", "tx", "flash", "storage", "crash", "watchdog test", "aprs", "data", "dmrip"}
PORT_RE = re.compile(r"^(COM[1-9][0-9]{0,2}|/dev/tty[A-Za-z0-9._-]{1,32})$")
LABEL_RE = re.compile(r"^[A-Za-z0-9_-]{1,16}$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
NUM_RE = re.compile(r"^\s*([A-Za-z_][\w.\-]*)\s*[=:]\s*(-?\d+(?:\.\d+)?)\s*$")


def allowed(cmd: list) -> bool:
    """The only requests this tool may send"""
    if cmd in (["version"], ["m17", "bench"]):
        return True
    if len(cmd) == 4 and cmd[:3] == ["tasks", "cpu", "--window"]:
        try:
            return 0.5 <= float(cmd[3]) <= 10
        except ValueError:
            return False
    return len(cmd) == 3 and cmd[:2] == ["view", "--section"] and cmd[2] in VIEW_SECTIONS


def plan(reps: int, interval: float) -> list:
    """(file name, request, seconds to wait after it) in order"""
    steps = [("version.txt", ["version"], 0), ("cpu_before.txt", ["tasks", "cpu", "--window", "2"], 0),
             ("tasks_before.txt", ["view", "--section", "tasks"], 0)]
    for i in range(1, reps + 1):
        steps.append((f"bench{i}.txt", ["m17", "bench"], interval if i < reps else 0))
    steps += [("tasks_after.txt", ["view", "--section", "tasks"], 0),
              ("cpu_after.txt", ["tasks", "cpu", "--window", "2"], 0),
              ("watchdog.txt", ["view", "--section", "watchdog"], 0),
              ("m17link.txt", ["view", "--section", "m17link"], 0),
              ("m17_c16.txt", ["view", "--section", "m17_c16"], 0),
              ("air.txt", ["view", "--section", "air"], 0)]
    for _, cmd, _ in steps:
        assert allowed(cmd), cmd
    return steps


def numbers(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        m = NUM_RE.match(line)
        if m:
            out[m.group(1)] = float(m.group(2))
    return out


def bench_stats(folder: pathlib.Path) -> dict:
    """key -> [values over the bench files]"""
    vals: dict = {}
    for f in sorted(folder.glob("bench*.txt")):
        for k, v in numbers(f.read_text(encoding="utf-8", errors="replace")).items():
            vals.setdefault(k, []).append(v)
    return vals


def stats_md(vals: dict, title: str) -> str:
    lines = [f"# {title}", "", "| key | n | mean | min | max | stdev |", "|---|---:|---:|---:|---:|---:|"]
    for k in sorted(vals):
        v = vals[k]
        sd = statistics.stdev(v) if len(v) > 1 else 0.0
        lines.append(f"| {k} | {len(v)} | {statistics.fmean(v):.3f} | {min(v):g} | {max(v):g} | {sd:.3f} |")
    if len(lines) == 4:
        lines.append("| (no numeric key=value lines in the bench files) | | | | | |")
    return "\n".join(lines) + "\n"


def validate(a) -> list:
    errs = []
    if not PORT_RE.match(a.port or ""):
        errs.append(f"--port {a.port!r}: expected COMn (or /dev/tty...)")
    client = pathlib.Path(a.client)
    if client.name != "rfoundry_debug.py" or not client.is_file():
        errs.append(f"--client {a.client!r}: the path of RadioFoundry's tools/rfoundry_debug.py")
    if not LABEL_RE.match(a.label or ""):
        errs.append(f"--label {a.label!r}: letters, digits, _ and -, at most 16 (A, B, C ...)")
    if a.sha256 is not None and not SHA_RE.match(a.sha256.lower()):
        errs.append("--sha256: the image's 64 hex digits (build_profiles.sh prints it)")
    if not 1 <= a.reps <= 20:
        errs.append("--reps: 1..20")
    if not 0 <= a.interval <= 120:
        errs.append("--interval: 0..120 seconds")
    return errs


def collect(a) -> int:
    errs = validate(a)
    if errs:
        for e in errs:
            print("bad input:", e, file=sys.stderr)
        return 2
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    out = pathlib.Path(a.out) if a.out else pathlib.Path("results") / f"{a.label}_{stamp}"
    out.mkdir(parents=True, exist_ok=False)
    manifest = {"tool": "hw_collect", "label": a.label, "port": a.port, "image_sha256": a.sha256,
                "reps": a.reps, "interval_s": a.interval, "started": dt.datetime.now().isoformat(timespec="seconds"),
                "python": sys.version.split()[0], "requests": []}
    failed = 0
    try:
        with hold(a.port, "hw_collect"):
            for name, cmd, wait in plan(a.reps, a.interval):
                if not allowed(cmd) or FORBIDDEN_WORDS & set(cmd):
                    raise SystemExit(f"refused request {cmd}")      # unreachable: plan() is fixed and checked
                argv = [sys.executable, str(pathlib.Path(a.client)), "--port", a.port, *cmd]
                print(f"[{a.label}] {' '.join(cmd)} -> {name}", flush=True)
                t0 = time.monotonic()
                try:
                    p = subprocess.run(argv, capture_output=True, text=True, timeout=a.timeout, **client_keeps_the_lock())
                    text, code = p.stdout + (("\n# stderr\n" + p.stderr) if p.stderr.strip() else ""), p.returncode
                except subprocess.TimeoutExpired:
                    text, code = f"# timed out after {a.timeout} s\n", -1
                (out / name).write_text(text, encoding="utf-8")
                failed += code != 0
                manifest["requests"].append({"file": name, "request": cmd, "exit": code,
                                             "seconds": round(time.monotonic() - t0, 2),
                                             "sha256": hashlib.sha256(text.encode()).hexdigest()})
                if wait:
                    time.sleep(wait)
    except PortHeld as e:
        print(f"not read: {e}", file=sys.stderr)
        out.rmdir()
        return 2
    manifest["finished"] = dt.datetime.now().isoformat(timespec="seconds")
    manifest["failed_requests"] = failed
    (out / "collect.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (out / "stats.md").write_text(stats_md(bench_stats(out), f"Bench statistics, image {a.label}"), encoding="utf-8")
    rep = [sys.executable, str(HERE / "c1a_report.py"), *[str(out / n) for n, _, _ in plan(a.reps, 0)
                                                           if not n.startswith(("version", "air"))]]
    if a.sha256:
        rep += ["--sha256", a.sha256.lower()]
    r = subprocess.run(rep + ["-o", str(out / "summary.md")], capture_output=True, text=True)
    print(f"summary: {out / 'summary.md'} (c1a_report exit {r.returncode}); {failed} request(s) failed")
    return 1 if failed else 0


def compare(a) -> int:
    da, db = pathlib.Path(a.a), pathlib.Path(a.b)
    for d in (da, db):
        if not (d / "collect.json").is_file():
            print(f"{d}: not a hw_collect folder", file=sys.stderr)
            return 2
    ma, mb = (json.loads((d / "collect.json").read_text(encoding="utf-8")) for d in (da, db))
    va, vb = bench_stats(da), bench_stats(db)
    lines = [f"# {ma['label']} vs {mb['label']}", "",
             f"- {ma['label']}: image {ma.get('image_sha256')}, {ma['reps']} benches, started {ma['started']}",
             f"- {mb['label']}: image {mb.get('image_sha256')}, {mb['reps']} benches, started {mb['started']}", "",
             f"| key | {ma['label']} mean | {mb['label']} mean | delta | delta % | {ma['label']} stdev | "
             f"{mb['label']} stdev |", "|---|---:|---:|---:|---:|---:|---:|"]
    for k in sorted(set(va) & set(vb)):
        x, y = statistics.fmean(va[k]), statistics.fmean(vb[k])
        pct = f"{100.0 * (y - x) / x:+.1f}" if x else "-"
        sx = statistics.stdev(va[k]) if len(va[k]) > 1 else 0.0
        sy = statistics.stdev(vb[k]) if len(vb[k]) > 1 else 0.0
        lines.append(f"| {k} | {x:.3f} | {y:.3f} | {y - x:+.3f} | {pct} | {sx:.3f} | {sy:.3f} |")
    only = sorted(set(va) ^ set(vb))
    if only:
        lines += ["", "Keys in only one of them: " + ", ".join(only)]
    lines += ["", "A difference smaller than the larger stdev is not a result. Hardware values only: nothing here is "
              "simulated."]
    text = "\n".join(lines) + "\n"
    if a.o:
        pathlib.Path(a.o).write_text(text, encoding="utf-8")
    print(text)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--port", required=True)
    c.add_argument("--client", required=True, help="RadioFoundry's tools/rfoundry_debug.py")
    c.add_argument("--label", required=True)
    c.add_argument("--sha256", help="the image's SHA-256 (what was flashed)")
    c.add_argument("--reps", type=int, default=5)
    c.add_argument("--interval", type=float, default=10.0, help="seconds between bench runs")
    c.add_argument("--timeout", type=float, default=60.0, help="seconds per request")
    c.add_argument("--out")
    p = sub.add_parser("compare")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("-o")
    p = sub.add_parser("plan", help="print the requests collect would send, and send nothing")
    p.add_argument("--reps", type=int, default=5)
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        for name, cmd, wait in plan(a.reps, 0):
            print(f"{name:18} {' '.join(cmd)}")
        return 0
    return collect(a) if a.cmd == "collect" else compare(a)


if __name__ == "__main__":
    sys.exit(main())
