#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 27A combined stability campaign on the Preview 1 RC1 host simulator (SIMULATION, SYNTHETIC events).

Seeded random use of everything RC1 puts on the radio's screen, in one simulator (uiSimRC1, overlay 1500): Home E.3,
Messenger V2 (Chats), Settings, the M17 screen, the Audio Test (meter, recordings in the original, 3200 and 1600
modes, playback, statistics, interruption by the operator's PTT, leaving in the middle), Device info, theme changes,
received messages, calls and reports, GPS and battery changes, and restarts. It runs in chunks, each a separate
simulator process, and records the seed, the scripts of failed chunks, and the counts below.

Every chunk ends with Back four times and a held Back, and must then hold, with the simulator's own counters:
  depth=0                 the screen stack is back at the home (no stuck screen, no lost transition)
  m17requests=0           no M17 transmission was queued by any host path
  m17l_armed=0            the host link was never armed (Remote TX stays off: random keys are not the operator)
  tx <= pttdown count     the radio core never started more transmissions than the script pressed PTT (the simulated
                          operator's own PTT, used only to interrupt the Audio Test). Fewer is allowed and counted in
                          "ptt_not_transmitted": the radio refuses TX where it must (random keys tune the VFO outside the
                          TX bands, e.g. 162.550 MHz, or pick a receive-only channel)
  m17a_sends: every message the messenger sent is traced to the key that sent it, and that key must be OK on a Send
                          row of the message editor (random keys can write a quick reply and press Send: that is the
                          operator's own path, counted in "operator_sends"; a send from anywhere else fails the chunk)
Recorded, not asserted: m17l_remote, the operator's own Remote TX switch (M17 > M17 Apps & Link > Remote TX). Random
presses on the radio's own keys can reach it, and the radio treats its own keys as the operator by design, so a chunk
that ends with it on is counted in "remote_switch_on_chunks" and reported, never read as an authorization: nothing in
the campaign asks the host link to transmit (armed stays 0 and no request is ever queued, both asserted).
Key lock: random Settings changes can turn auto lock on, and a long wait then locks the keys (the feature, as designed).
A chunk whose keys are locked before the unwind gets a held * (long QUICK, which unlocks from any screen) first, and
is counted in "auto_lock_unlocked".
A chunk also fails on a non-zero exit or any ASan/UBSan report (build the simulator with SANITIZE=1).

The host link's arming question is only reached through the m17host script word, which this campaign never uses.

    make -C firmware/_work/pr/tests/host -B SANITIZE=1 uiSimRC1
    python tools/phase27a/stability.py --sim firmware/_work/pr/tests/host/uiSimRC1 --actions 50000 \\
        --seed 2027 --out docs/phase27a/data/stability_seed2027.json

Nothing here touches a radio, a microphone or a serial port.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import random
import re
import resource
import subprocess
import time

BASE = "m17 dlmode:m17 m17tx:3,ALL"
KEYS = [("up", 14), ("down", 16), ("ok", 12), ("back", 12), ("left", 2), ("right", 2), ("ctx", 3),
        ("long:back", 2)] + [(str(d), 2) for d in range(10)]
CALLS = ["4X1ABC", "4Z5XYZ", "N0PEER", "MM9PDY", "4X1LNGNM"]
TEXTS = ["QRV", "hi", "On_my_way", "הגעתי_לנקודה", "Meeting_at_08:30_(גבעה_3)"]
UNWIND = "back back back back long:back"
SAN = re.compile(r"ERROR: AddressSanitizer|runtime error:|LeakSanitizer|SUMMARY: UndefinedBehaviorSanitizer")
AT = "long:back dlmode:m17 ok 8 8"	# from anywhere: the home, then M17 > Audio Test on an M17 channel
DD = "long:back ok 8 9"			# from anywhere: the home, then M17 > Device info

# one Audio Test cycle: a menu row (0 meter, 1 original, 2 3200, 3 1600), then what happens to it
AT_ROWS = {"meter": "", "orig": "down", "c3200": "down down", "c1600": "down down down"}


def _audio_cycle(rng):
    """one synthetic Audio Test cycle and its kind (for the counts)"""
    kind = rng.choice(list(AT_ROWS))
    pre = f"{AT} {AT_ROWS[kind]} ok".replace("  ", " ")
    how = rng.random()
    if kind == "meter":
        return "meter", f"{pre} wait:{rng.randint(200, 1500)} ok back"
    if how < 0.55:	# record, stop, play to the end, statistics, leave (the take is wiped)
        return "record_play", (f"{pre} wait:{rng.randint(600, 2500)} ok wait:600 back down down ok wait:3500 back "
                               "down down down down down ok back back")
    if how < 0.75:	# the operator's PTT stops the recording
        return "ptt_interrupt", f"{pre} wait:{rng.randint(300, 1500)} pttdown wait:200 pttup wait:200 back"
    if how < 0.9:	# leave in the middle of a recording (held Back)
        return "leave_recording", f"{pre} wait:{rng.randint(100, 1500)} long:back"
    return "leave_playback", (f"{pre} wait:1500 ok wait:600 back down down ok wait:{rng.randint(100, 1500)} "
                              "long:back")


def _event(rng, counts):
    r = rng.random()
    c = rng.choice(CALLS)
    if r < 0.22:
        counts["messages"] += 1
        return f"m17apps:msg,{c},{rng.choice(TEXTS)}"
    if r < 0.32:
        return f"m17apps:report,{c}"
    if r < 0.47:
        return (f"dlmode:m17 rssi:{rng.randint(-125, -60)} m17rx:{c},ALL,3,"
                f"{rng.choice(['voice', 'voice-data', 'data'])} wait:{rng.randint(100, 1500)} m17end")
    if r < 0.55:
        counts["gps"] += 1
        return f"gps:{rng.choice(['none', 'off', 'search', 'fix'])}"
    if r < 0.63:
        counts["battery"] += 1
        return f"battery:{rng.randint(0, 100)}"
    if r < 0.70:
        counts["theme"] += 1
        return f"theme:{rng.choice(['dark', 'light'])}"
    if r < 0.73:
        counts["restart"] += 1
        return "reboot"
    if r < 0.76:
        counts["settings"] += 1
        return f"long:back ok 7 {rng.choice('12345')} wait:200"
    if r < 0.80:
        return f"wait:{rng.choice([100, 500, 2000, 60000])}"
    if r < 0.90:
        counts["diag_screen"] += 1
        return f"{DD} wait:200 " + " ".join(["down"] * rng.randint(0, 25))
    kind, s = _audio_cycle(rng)
    counts["audio_cycles"] += 1
    counts["audio_" + kind] = counts.get("audio_" + kind, 0) + 1
    return s


def script(rng, n, counts):
    keys, weights = zip(*KEYS)
    out = []
    for _ in range(n):
        if rng.random() < 0.08:
            out.append(_event(rng, counts))
        else:
            out.append(rng.choices(keys, weights)[0])
    counts["actions"] += n
    return out


def _probe(exe, host, text, key, png):
    """read one value the simulator checks: an expectation that cannot hold prints what it got"""
    r = subprocess.run([exe, "--geom", "240x320", "--map", "D", "--script", f"{text} expect:{key}=PROBE",
                        "--out", str(png)], cwd=host, capture_output=True, text=True, timeout=1800)
    m = re.search(rf"expected {key}=PROBE, got (\S*)", r.stdout + r.stderr)
    return m.group(1) if m else None


SEND_LABELS = ("Send", "שליחה")


def _sim(exe, host, text, png):
    r = subprocess.run([exe, "--geom", "240x320", "--map", "D", "--script", text, "--out", str(png)],
                       cwd=host, capture_output=True, text=True, timeout=1800)
    return r.returncode, r.stdout + r.stderr


def _trace_sends(exe, host, words, total, png):
    """for each message sent, the word that sent it: (index, word, screen, focus before it)"""
    found = []
    lo = 0
    for k in range(1, total + 1):
        hi = len(words)
        while hi - lo > 1:	# the shortest prefix after which k messages were sent
            mid = (lo + hi) // 2
            got = _probe(exe, host, " ".join(words[:mid]), "m17a_sends", png)
            if got is not None and got.isdigit() and int(got) >= k:
                hi = mid
            else:
                lo = mid
        pre = " ".join(words[:hi - 1])
        found.append({"word": hi - 1, "key": words[hi - 1], "screen": _probe(exe, host, pre, "screen", png),
                      "focus": _probe_text(exe, host, pre, "focus", png)})
        lo = hi
    return found


def _probe_text(exe, host, text, key, png):
    r = subprocess.run([exe, "--geom", "240x320", "--map", "D", "--script", f"{text} expect:{key}=PROBE",
                        "--out", str(png)], cwd=host, capture_output=True, text=True, timeout=1800)
    m = re.search(rf"expected {key}=PROBE, got (.*?) \(screen ", r.stdout + r.stderr)
    return m.group(1) if m else None


def _check_chunk(exe, host, body, ptt, out, index):
    """run one chunk and hold it to the checks in the module text; a dict with the outcome"""
    png = out / "s.png"
    c = {}
    pre = f"{BASE} wait:300 {body}"
    unlock = ""
    if _probe(exe, host, pre, "locked", png) == "1":
        unlock = " long:quick"
        c["unlocked"] = True
    sends, tx = 0, ptt
    for _ in range(4):
        text = (f"{pre}{unlock} {UNWIND} wait:300 expect:depth=0 expect:m17requests=0 expect:m17l_armed=0 "
                f"expect:m17a_sends={sends} expect:tx={tx}")
        rc, log = _sim(exe, host, text, png)
        c["rc"] = rc
        san = SAN.search(log)
        m = re.search(r"FAIL expected (m17a_sends|tx)=(\d+), got (\d+)", log)
        if san or rc == 0 or not m:
            break
        key, got = m.group(1), int(m.group(3))
        if key == "tx" and got < ptt and tx == ptt:
            tx = got
            c["ptt_not_transmitted"] = ptt - got
            continue
        if key == "m17a_sends" and sends == 0 and got > 0:
            words = f"{pre}{unlock}".split()
            trace = _trace_sends(exe, host, words, got, png)
            c["sends"] = trace
            bad = [t for t in trace if not (t["key"] == "ok" and t["screen"] == "m17a-write" and
                                            (t["focus"] or "").startswith(SEND_LABELS))]
            if bad:
                c["failure"] = f"message sent other than by OK on Send: {bad[0]}"[:300]
                break
            sends = got
            c["operator_sends"] = got
            continue
        break
    if "failure" not in c and (rc != 0 or san):
        m = re.search(r"FAIL .*", log)
        c["failure"] = (m.group(0) if m else (san.group(0) if san else f"exit {rc}"))[:300]
    if "failure" in c:
        (out / f"chunk{index:04}.txt").write_text(text + "\n", encoding="utf-8")
    else:
        c["remote_switch"] = _probe(exe, host, text.split(" expect:")[0], "m17l_remote", png)
    return c


def run(exe, host, seed=2027, actions=50000, chunk=500, out=None, deadline_s=None):
    out = pathlib.Path(out or ".")
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    counts = {"actions": 0, "audio_cycles": 0, "diag_screen": 0, "messages": 0, "gps": 0, "battery": 0, "theme": 0,
              "restart": 0, "settings": 0, "ptt_presses": 0}
    res = {"evidence": "SIMULATION", "seed": seed, "actions_requested": actions, "chunk": chunk,
           "sim": os.path.basename(exe), "chunks": [], "failures": [], "completed": False}
    done = 0
    t0 = time.monotonic()
    while done < actions:
        if deadline_s and time.monotonic() - t0 > deadline_s:
            res["stopped"] = "deadline"
            break
        n = min(chunk, actions - done)
        acts = script(rng, n, counts)
        body = " ".join(acts)
        ptt = body.split().count("pttdown")
        counts["ptt_presses"] += ptt
        before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        t = time.monotonic()
        c = _check_chunk(exe, host, body, ptt, out, len(res["chunks"]))
        c.update({"index": len(res["chunks"]), "actions": n, "seconds": round(time.monotonic() - t, 2), "ptt": ptt,
                  "max_rss_kib": max(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss, before)})
        for k in ("operator_sends", "ptt_not_transmitted"):
            counts[k] = counts.get(k, 0) + c.get(k, 0)
        counts["auto_lock_unlocked"] = counts.get("auto_lock_unlocked", 0) + int(c.get("unlocked", False))
        if "failure" in c:
            res["failures"].append({"chunk": c["index"], "why": c["failure"], "script": f"chunk{c['index']:04}.txt"})
        res["chunks"].append(c)
        done += n
    # an endurance run (--minutes) is complete when it ran for its whole time; a count run when it ran every action
    res["completed"] = done >= actions or res.get("stopped") == "deadline"
    (out / "s.png").unlink(missing_ok=True)	# the simulator's last frame: scratch, not a result
    res["remote_switch_on_chunks"] = sum(1 for c in res["chunks"] if c.get("remote_switch") == "1")
    res["actions_run"] = done
    res["counts"] = counts
    res["seconds"] = round(time.monotonic() - t0, 1)
    res["max_rss_kib"] = max((c["max_rss_kib"] for c in res["chunks"]), default=0)
    # memory growth: each chunk is a fresh process, so growth shows as a rising RSS between chunks of equal length
    # RUSAGE_CHILDREN keeps the largest child so far: a high-water mark over all simulator runs, not a per-chunk size
    # and not a leak measure (every chunk is a fresh process)
    rss = [c["max_rss_kib"] for c in res["chunks"]]
    res["rss_first_last_kib"] = [rss[0], rss[-1]] if rss else []
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sim", required=True)
    ap.add_argument("--actions", type=int, default=50000)
    ap.add_argument("--chunk", type=int, default=500)
    ap.add_argument("--seed", type=int, default=2027)
    ap.add_argument("--minutes", type=float, default=None, help="stop after this long (an endurance run)")
    ap.add_argument("--sanitizers", default="", help="recorded in the results (how the simulator was built)")
    ap.add_argument("--source", default="", help="recorded: the source commit the simulator was built from")
    ap.add_argument("--host", default=None, help="the simulator's working directory (default: its own directory)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    exe = os.path.abspath(a.sim)
    res = run(exe, os.path.abspath(a.host) if a.host else os.path.dirname(exe), a.seed, a.actions, a.chunk, pathlib.Path(a.out).resolve().with_suffix(""),
              a.minutes * 60 if a.minutes else None)
    res["sanitizers"] = a.sanitizers
    res["source_commit"] = a.source
    pathlib.Path(a.out).write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{res['actions_run']} actions, {len(res['chunks'])} chunks, {len(res['failures'])} failed, "
          f"{res['seconds']} s, audio cycles {res['counts']['audio_cycles']}, completed {res['completed']}")
    return 1 if res["failures"] or not res["completed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
