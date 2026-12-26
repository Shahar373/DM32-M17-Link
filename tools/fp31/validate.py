#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FP3.1 endurance and reproducibility (docs/fp31/VALIDATION.md). The CI workflow and a local run use this same file.

    validate.py verify   --candidate DIR --sha FULL_SHA             the checkout is that commit and nothing else
    validate.py plan     REQUEST.json                               what a validation branch asks for, checked (CI)
    validate.py run      SUITE --candidate DIR --out DIR [...]      gateway | lease | apps | storage | sdr | firmware
    validate.py compare  DIR                                        records of independent firmware builds are equal
    validate.py estimate [--minutes M] [--profiles N]               runtime before anything is started

The runners are the repository's own; this adds the verdict that most of them lack: a run that only wrote a report did not
pass. HOST / SIMULATION: no radio, no RF, no Telegram, no Pi. Firmware images are compared and then deleted; only SHA-256 and size leave."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SHA = re.compile(r"[0-9a-f]{40}")
SUITES = ("gateway", "lease", "apps", "storage", "sdr", "firmware")
PROFILES = ("m17link-fp3-full", "m17link-dedicated", "m17link-engineering")
MAX_MINUTES = 330                          # a GitHub job ends at 360
# Growth after warm-up that is no longer noise. 30 minutes cannot see a slow leak; the limits only catch a real one.
RSS_MB_PER_H, FD_GROWTH, THREAD_GROWTH, HEAP_KB_PER_ROUND = 40.0, 20, 8, 20.0


class Bad(Exception):
    pass


def git(d, *a):
    r = subprocess.run(["git", "-C", str(d), *a], capture_output=True, text=True)
    if r.returncode:
        raise Bad(f"git {' '.join(a)}: {r.stderr.strip()}")
    return r.stdout.strip()


def verify(d, sha) -> dict:
    if not SHA.fullmatch(sha or ""):
        raise Bad("a candidate is named by its full 40-digit SHA, never by a branch")
    if git(d, "rev-parse", "HEAD") != sha:
        raise Bad(f"checked out {git(d, 'rev-parse', 'HEAD')}, wanted {sha}")
    dirty = git(d, "status", "--porcelain", "--untracked-files=normal")
    if dirty:
        raise Bad(f"the candidate tree has changes: {dirty.splitlines()[0]}")
    return {"candidate": sha, "tree": git(d, "rev-parse", "HEAD^{tree}"), "commit_time": git(d, "log", "-1", "--format=%cI"),
            "subject": git(d, "log", "-1", "--format=%s")}


def load_request(path) -> dict:
    q = json.loads(Path(path).read_text(encoding="utf-8"))
    if q.get("schema") != "fp31.validation" or q.get("version") != 1:
        raise Bad("not an fp31.validation v1 request")
    if set(q) - {"schema", "version", "candidate", "suites", "minutes", "profiles", "expect"}:
        raise Bad("unknown field in the request")
    if not SHA.fullmatch(str(q.get("candidate"))):
        raise Bad("candidate must be a full SHA")
    q.setdefault("minutes", 30)
    q.setdefault("profiles", ["auto"])
    q.setdefault("expect", {})
    if not q.get("suites") or set(q["suites"]) - set(SUITES):
        raise Bad(f"suites: some of {', '.join(SUITES)}")
    if not isinstance(q["minutes"], int) or not 1 <= q["minutes"] <= MAX_MINUTES:
        raise Bad(f"minutes: 1 to {MAX_MINUTES}")
    if any(not re.fullmatch(r"auto|m17link-[a-z0-9-]+", p) for p in q["profiles"]):
        raise Bad("profiles: names of build_profiles.sh, or auto")
    if any(not re.fullmatch(r"[0-9a-f]{64}", v) for v in q["expect"].values()):
        raise Bad("expect: profile -> SHA-256")
    return q


def known_profiles(d, wanted) -> list:
    """The wanted profiles that this candidate has. A named one that is missing is an error; auto takes what is there."""
    out, auto = [], "auto" in wanted
    for p in PROFILES if auto else wanted:
        r = subprocess.run([str(Path(d) / "firmware/scripts/build_profiles.sh"), "--vars", p], capture_output=True, text=True)
        if f"M17LINK_PROFILE={p}" in r.stdout.split():
            out.append(p)
        elif not auto:
            raise Bad(f"the candidate has no profile {p}")
    if not out:
        raise Bad("the candidate has none of the profiles")
    return out


# ---- verdicts -----------------------------------------------------------------------------------------------------------
def growth_per_h(samples, key="rss_mb", restart_drop=0.25):
    """MB per hour between the middle and the last third of the longest stretch without a restart (a restart shows as
    a drop of CPU time). None: too short to say."""
    runs, cur = [], []
    for s in samples:
        if cur and s.get("cpu_s", 0) < cur[-1].get("cpu_s", 0):
            runs.append(cur)
            cur = []
        cur.append(s)
    runs.append(cur)
    r = max(runs, key=len)
    if len(r) < 30:
        return None
    n = len(r) // 3
    a, b = r[n:2 * n], r[2 * n:]
    dt = statistics.fmean(x["t_s"] for x in b) - statistics.fmean(x["t_s"] for x in a)
    return (statistics.median(x[key] for x in b) - statistics.median(x[key] for x in a)) / dt * 3600


def judge(checks):
    """[(name, ok or None, seen)] -> the record. None is 'not checked' and is never a pass."""
    rows = [{"check": n, "result": "pass" if ok else "not_checked" if ok is None else "FAIL", "seen": seen} for n, ok, seen in checks]
    return {"checks": rows, "pass": all(r["result"] == "pass" for r in rows)}


def clean_end(rc):
    """SIGTERM was sent. uvicorn shuts down and then raises the same signal again, so -15 is its normal end. A gateway that hangs is
    killed by the harness (-9), and a crash gives another number."""
    return ("clean end after SIGTERM", rc in (0, -15), rc)


def judge_gateway(rep, minutes):
    cr, ws = rep.get("crash_recovery") or {}, rep["ws"]
    g = growth_per_h(rep["samples"])
    delivered = rep["outgoing_states_at_end"].get("TRANSMITTED", 0) + rep["outgoing_states_at_end"].get("ACKNOWLEDGED", 0)
    return [("ran for the whole time", rep["duration_s"] >= minutes * 60, rep["duration_s"]),
            ("killed and healthy again", (cr["restart_to_healthy_s"] < 60) if cr else None, cr.get("restart_to_healthy_s")),
            ("nothing sent by itself after the kill", cr.get("sent_automatically_after_restart") == 0 if cr.get("queued_before_kill") else None,
             cr.get("sent_automatically_after_restart")),
            ("synthetic messages were delivered", delivered > 0 and rep["post_to_acknowledged_s"]["n"] > 0, rep["outgoing_states_at_end"]),
            ("messages from the simulated stations arrived", rep["incoming_messages_stored"] > 0, rep["incoming_messages_stored"]),
            ("TX budget: 120 and 360 s in any hour", rep["tx_budget_check"]["max_in_any_hour"] <= 120 and
             rep["tx_budget_check"]["max_airtime_s_in_any_hour"] <= 360, rep["tx_budget_check"]),
            ("no gap in the event stream", not ws["seq_gaps"], ws["seq_gaps"]),
            (f"memory grows less than {RSS_MB_PER_H:.0f} MB/h", None if g is None else g < RSS_MB_PER_H, g if g is None else round(g, 1)),
            ("no error in the harness", rep["error_count"] == 0, rep["errors"][:3]),
            clean_end(rep["clean_exit_code"])]


# views in which the simulated gateway has no coordinate to show; they are asked for leaks only
LOCATION_EMPTY = ("view status", "view field", "view telemetry/field", "view hddata")


def judge_vehicle(rep, minutes):
    bad = [c for c in rep["checks"] if c["result"] == "FAIL"]
    skipped = [c["check"] for c in rep["checks"] if c["result"] == "not_checked"]
    # that check needs two hours by its own definition; any other unchecked one is reported as such
    other = [c for c in skipped if not (c.startswith("heartbeats") and minutes < 120)]
    return [("every expectation of the vehicle run", not bad, bad[:5] or rep["checks_summary"]),
            ("every expectation was checked", None if other else True, skipped),
            clean_end(rep["clean_exit_code"])]


def judge_location(rep, minutes):
    seen = rep["with_and_without_a_coordinate"]
    empty = [k for k, (n, _) in seen.items() if k.endswith(" on") and not n and k.split(",")[0] not in LOCATION_EMPTY]
    leaks = [k for k, (n, _) in seen.items() if k.endswith(" off") and n]
    return [("ran for the whole time", rep["duration_s"] >= minutes * 60, rep["duration_s"]),
            ("all 16 combinations of the switches", rep["combinations_seen"] == 16, rep["combinations_seen"]),
            ("no coordinate where a switch forbids it", not rep["wrong_count"] and not leaks, rep["wrong"][:3] or leaks),
            ("and the search does see one where it is allowed", len(seen) >= 20 and not empty, empty or len(seen)),
            ("killed and started again", rep["kills"] > 0, rep["kills"]),
            ("every old point is unchanged", rep["old_points"] > 0 and rep["old_points_unchanged"], rep["old_points"]),
            clean_end(rep["clean_exit_code"])]


def judge_apps(rep, minutes):
    out = [("no application ended early", not rep["exited_early"], rep["exited_early"]),
           ("no probe failed", not rep["errors"], rep["errors"][:3]),
           ("ran for the whole time", rep["minutes"] >= minutes * 0.99, rep["minutes"])]
    for n, p in rep["processes"].items():
        s = p["rss_slope_kb_per_hour_second_half"]
        out += [(f"{n}: memory grows less than {RSS_MB_PER_H:.0f} MB/h", None if s is None or minutes < 20 else s / 1024 < RSS_MB_PER_H,
                 s if s is None else round(s / 1024, 1)),
                (f"{n}: open files", p["fds_last"] - p["fds_first"] <= FD_GROWTH, [p["fds_first"], p["fds_last"]]),
                (f"{n}: threads", p["threads_last"] - p["threads_first"] <= THREAD_GROWTH, [p["threads_first"], p["threads_last"]])]
    return out


def judge_heap(rep):
    # station_map/growing keeps about 1.4 KB for each station by design (docs/phase16/PERFORMANCE.md)
    return [(f"{k}: live heap per round", v["verdict"]["py_heap_kb_per_round_after_warmup"] < HEAP_KB_PER_ROUND,
             v["verdict"]["py_heap_kb_per_round_after_warmup"]) for k, v in rep["runs"].items() if k != "station_map/growing"]


def judge_sdr(r, minutes):
    sent, rss = r["texts_sent_clean"], r["rss_mb_first_last_max"]
    return [("the whole signal", r["signal_s"] >= minutes * 60, r["signal_s"]),
            ("at least 99.5 % of the clean texts decoded", sent > 0 and r["texts_decoded_exact"] >= 0.995 * sent, [r["texts_decoded_exact"], sent]),
            ("no damaged text accepted", r["accepted_damaged_count"] == 0, r["accepted_damaged"]),
            ("no false detection", r["false_detections"] == 0, r["false_detections"]),
            ("every voice message seen", r["voice_events"] == r["voice_sent"] > 0, [r["voice_events"], r["voice_sent"]]),
            # sampled at every report (300 s of signal), so a run under 10 minutes has nothing to compare
            ("memory grows less than 40 MB", None if not rss else rss[1] - rss[0] < 40, rss)]


# ---- suites -------------------------------------------------------------------------------------------------------------
class Suite:
    def __init__(self, a):
        self.a, self.d, self.out = a, Path(a.candidate).resolve(), Path(a.out).resolve()
        self.out.mkdir(parents=True, exist_ok=True)
        # the candidate's own code, whatever is installed
        py = [self.d / p for p in ("host/sdk/python", "gateway/vgw", "gateway", "updater", "station_map", "home_station", "sdr", "hddata", "datavoice")]
        self.env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, py)), PYTHONDONTWRITEBYTECODE="1")
        self.checks: list = []

    def start(self, name, *cmd):
        log = open(self.out / f"{name}.log", "wb")
        return name, subprocess.Popen([str(c) for c in cmd], cwd=self.d, env=self.env, stdout=log, stderr=subprocess.STDOUT)

    def finish(self, *procs):
        for name, p in procs:
            self.checks.append((f"{name} ended with 0", p.wait() == 0, p.returncode))

    def judged(self, name, fn, *args):
        """A report that is missing or not understood is a failure, not a skipped check."""
        try:
            rep = json.loads((self.out / name).read_text(encoding="utf-8"))
            self.checks += fn(rep, *args)
        except (OSError, ValueError, KeyError, TypeError) as e:
            self.checks.append((f"{name} is a whole report", False, f"{type(e).__name__}: {e}"))

    def gateway(self):
        m, t = self.a.minutes, self.d / "gateway/tests/endurance"
        self.finish(self.start("vehicle", sys.executable, t / "run_vehicle12h.py", "--hours", m / 60, "--out", self.out / "vehicle.json"),
                    self.start("gateway", sys.executable, t / "run_endurance.py", "--minutes", m, "--out", self.out / "gateway.json"),
                    self.start("location", sys.executable, self.d / "tools/fp31/location_run.py", "--minutes", m, "--out", self.out / "location.json"))
        self.judged("vehicle.json", judge_vehicle, m)
        self.judged("gateway.json", judge_gateway, m)
        self.judged("location.json", judge_location, m)

    def lease(self):
        """The hand-over, killed holders and gateway restarts, again and again. Ownership bugs are races."""
        tests = sorted(str(p.relative_to(self.d)) for pat in ("gateway/tests/integration/test_fp31_*lease*.py", "gateway/tests/integration/test_fp31_*contention*.py",
                                                              "tests/fp31_integration/test_*ownership*.py") for p in self.d.glob(pat))
        if not tests:
            raise Bad("the candidate has no lease tests")
        end, n, ran = time.monotonic() + min(self.a.minutes, 15) * 60, 0, []
        while n < 3 or time.monotonic() < end:
            n += 1
            # one process for each folder: their conftest modules share a name
            for folder in sorted({t.split("/")[0] for t in tests}):
                name, p = self.start(f"lease-{folder}", sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", *[t for t in tests if t.startswith(folder)])
                rc = p.wait()
                log = (self.out / f"{name}.log").read_text(encoding="utf-8", errors="replace")
                ran.append(log.strip().splitlines()[-1] if log.strip() else "")
                if rc or " skipped" in ran[-1]:
                    self.checks.append((f"round {n}, {folder}: passed, nothing skipped", False, ran[-1]))
                    return
        self.checks.append(("every round passed, nothing skipped", True, {"rounds": n, "files": tests, "last": ran[-2:]}))

    def apps(self):
        m = self.a.minutes
        p16 = self.d / "tools/phase16"
        self.finish(self.start("apps", sys.executable, p16 / "endurance.py", "--minutes", m, "--out", self.out),
                    self.start("heap", sys.executable, p16 / "mem_growth.py", "--rounds", 160, "--stations", 200, "--out", self.out),
                    self.start("stress", sys.executable, self.d / "tools/gateway_stress.py", "--long-seconds", min(900, m * 30), "--json", self.out / "stress.json"))
        self.judged("endurance.json", judge_apps, m)
        self.judged("mem_growth.json", judge_heap)

    def storage(self):
        w = Path(tempfile.mkdtemp(prefix="fp31-storage-"))
        try:
            for name, flags in (("rel", ["-DCMAKE_BUILD_TYPE=Release"]), ("asan", ["-DM17S_SANITIZE=ON"])):
                self.finish(self.start(f"{name}-configure", "cmake", "-S", self.d / "research/storage", "-B", w / name, *flags))
                self.finish(self.start(f"{name}-build", "cmake", "--build", w / name, "-j", os.cpu_count() or 2))
            self.finish(self.start("asan-tests", "ctest", "--test-dir", w / "asan", "--output-on-failure"))
            c, k = w / "rel/m17s_campaign", max(1, 100 if self.a.quick else 1)
            jobs = [("powercut", 10000), ("restarts", 10000), ("corrupt", 2000)]
            seeds = (18, self.a.seed) if self.a.seed != 18 else (18,)
            for seed in seeds:
                self.finish(*[self.start(f"{j}-{seed}", c, j, "--count", n // k, "--seed", seed, "--json", self.out / f"{j}-{seed}.jsonl") for j, n in jobs])
                self.finish(*[self.start(f"ops{kib}-{seed}", c, "ops", "--count", 100000 // k, "--kib", kib, "--seed", seed,
                                         "--json", self.out / f"ops{kib}-{seed}.jsonl") for kib in (64, 128, 256)])
        finally:
            shutil.rmtree(w, ignore_errors=True)

    def sdr(self):
        self.finish(self.start("sdr", sys.executable, "-m", "m17link_sdr", "endurance", "--seconds", self.a.minutes * 60, "--rate", "1M",
                               "--report-every", 300, "--seed", 2026, "--output", self.out / "sdr.json"))
        self.judged("sdr.json", judge_sdr, self.a.minutes)

    def firmware(self):
        """The candidate's own clean_build.sh: two fresh trees, cmp of the images, preflight and stack gate. A second,
        separate run of this suite (another CI runner, or another folder) is the independent build; `compare` joins them."""
        p = self.a.profile
        w = Path(tempfile.mkdtemp(prefix="fp31-fw-")) / "out"
        try:
            self.finish(self.start(f"build-{p}", self.d / "tools/fp3/clean_build.sh", w, p))
            img = [w / t / f"pr/build/m17link-{p}/rfoundry_dm32.bin" for t in "12"]
            sums = [hashlib.sha256(i.read_bytes()).hexdigest() if i.is_file() else None for i in img]
            same = None not in sums and img[0].read_bytes() == img[1].read_bytes()
            self.checks.append(("two fresh trees, the same bytes", same, sums))
            if self.a.expect:
                self.checks.append(("the recorded SHA-256", sums[0] == self.a.expect, sums[0]))
            rec = {"profile": p, "candidate": git(self.d, "rev-parse", "HEAD"), "sha256": sums[0], "size": img[0].stat().st_size if sums[0] else None}
            (self.out / f"image-{p}-{self.a.build or 'local'}.json").write_text(json.dumps(rec) + "\n")
        finally:
            shutil.rmtree(w.parent, ignore_errors=True)      # no image stays


def compare(folder) -> list:
    by: dict = {}
    for f in sorted(Path(folder).rglob("image-*.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        by.setdefault((r["profile"], r["candidate"]), []).append((r["sha256"], r["size"]))
    if not by:
        return [("records of firmware builds", False, "none")]
    return [(f"{p} at {c[:8]}: two independent builds are the same", len(v) >= 2 and len(set(v)) == 1 and v[0][0] is not None, v) for (p, c), v in by.items()]


def estimate(minutes, profiles) -> list:
    """Job minutes on a 4-core x86 runner. Sources and measured values: docs/fp31/VALIDATION.md."""
    return [("gateway", minutes + 4), ("lease", min(minutes, 15) + 4), ("apps", max(minutes, 20) + 4), ("storage", 12), ("sdr", 4 + round(minutes / 6)),
            (f"firmware, {profiles} profiles x 2 runners", profiles * 2 * 5)]


def report(name, rec, out) -> int:
    print(f"{name}: {'PASS' if rec['pass'] else 'NOT PASSED'}")
    for c in rec["checks"]:
        print(f"  {c['result']:11} {c['check']}: {json.dumps(c['seen'], ensure_ascii=False, default=str)[:200]}")
    if out:
        Path(out, f"verdict-{name}.json").write_text(json.dumps(rec, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(f"### {name}: {'pass' if rec['pass'] else 'NOT PASSED'}\n\n" + "".join(f"- {c['result']}: {c['check']}\n" for c in rec["checks"]))
    return 0 if rec["pass"] else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = ap.add_subparsers(dest="cmd", required=True)
    p = s.add_parser("verify")
    p.add_argument("--candidate", required=True)
    p.add_argument("--sha", required=True)
    p = s.add_parser("plan")
    p.add_argument("request")
    p.add_argument("--candidate", help="also check this checkout and choose its profiles")
    p = s.add_parser("run")
    p.add_argument("suite", choices=SUITES)
    p.add_argument("--candidate", default=".")
    p.add_argument("--out", required=True)
    p.add_argument("--minutes", type=int, default=30)
    p.add_argument("--profile", default=PROFILES[0])
    p.add_argument("--build", default="", help="name of this independent build, for compare")
    p.add_argument("--expect", default="", help="the image's recorded SHA-256")
    p.add_argument("--seed", type=int, default=18)
    p.add_argument("--quick", action="store_true", help="storage: a hundredth of the campaign, to try the harness")
    p = s.add_parser("compare")
    p.add_argument("folder")
    p = s.add_parser("estimate")
    p.add_argument("--minutes", type=int, default=30)
    p.add_argument("--profiles", type=int, default=3)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "verify":
            print(json.dumps(verify(a.candidate, a.sha), indent=1, ensure_ascii=False))
        elif a.cmd == "plan":
            q = load_request(a.request)
            out = {"candidate": q["candidate"], "minutes": q["minutes"], "suites": json.dumps([x for x in q["suites"] if x != "firmware"]), "firmware": "[]"}
            if a.candidate:
                verify(a.candidate, q["candidate"])
                if "firmware" in q["suites"]:
                    out["firmware"] = json.dumps([{"profile": p, "expect": q["expect"].get(p, "")} for p in known_profiles(a.candidate, q["profiles"])])
            for k, v in out.items():
                print(f"{k}={v}")
        elif a.cmd == "run":
            x = Suite(a)
            getattr(x, a.suite)()
            return report(a.suite + (f"-{a.profile}" if a.suite == "firmware" else ""), judge(x.checks), x.out)
        elif a.cmd == "compare":
            return report("independent-builds", judge(compare(a.folder)), None)
        else:
            rows = estimate(a.minutes, a.profiles)
            for n, m in rows:
                print(f"{m:5d} min  {n}")
            print(f"{sum(m for _, m in rows):5d} job minutes in total; about {max(m for _, m in rows[:5])} min by the clock when the runners are free")
    except Bad as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
