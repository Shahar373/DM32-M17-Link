#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 27A: SYNTHETIC device-diagnostics example reports for the Preview 1 RC1 evaluation package.

Six invented snapshots of an m17link-preview radio, each made from the Phase 26A healthy fixture (itself produced by
the firmware's own formatters from invented values, tests/device_diagnostics/c/emit_fixtures.c) with a few keys
changed, then read by the real collector code (tools/device-diagnostics/devdiag.py parse_text) into the same
summary, JSON and offline HTML report a radio reading would give:

  healthy             nothing wrong after 10 minutes
  low_stack           the radio task's stack nearly used up (96 B free)
  low_heap            the heap nearly used up (700 B at its lowest)
  audio_exhaustion    the Audio Test ran out of its 8192-byte memory (no_memory, the pool full)
  unexpected_restart  a watchdog restart after 2 hours with a crash record of the ui task
  missing_fields      an older or partial answer: the audio view did not answer and keys are missing

None is a radio reading: every report says SYNTHETIC. Nothing here opens a port.

    python tools/phase27a/make_diag_examples.py           # writes docs/phase27a/diagnostics/examples/
    python tools/phase27a/make_diag_examples.py --check   # exit 1 if a written file differs
"""
from __future__ import annotations

import argparse
import importlib.util
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/phase27a/diagnostics/examples"
BASE = ROOT / "tools/device-diagnostics/fixtures/healthy_before.txt"
WHEN = "2026-12-01T09:00:00Z"


def _devdiag():
    spec = importlib.util.spec_from_file_location("devdiag", ROOT / "tools/device-diagnostics/devdiag.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _set(text: str, changes: dict, drop=()) -> str:
    out = []
    for ln in text.splitlines():
        k = ln.split("=", 1)[0] if "=" in ln and not ln.startswith("#") else None
        if k in drop:
            continue
        if k in changes:
            ln = f"{k}={changes[k]}"
        out.append(ln)
    return "\n".join(out) + "\n"


def _drop_view(text: str, view: str) -> str:
    out, skip = [], False
    for ln in text.splitlines():
        if ln.startswith("## view "):
            skip = ln == f"## view {view}"
        if not skip:
            out.append(ln)
    return "\n".join(out) + "\n"


def scenarios() -> dict[str, tuple[str, str]]:
    base = BASE.read_text(encoding="utf-8")
    base = _set(base, {"dd.profile": "m17link-preview", "dd.fw": "rc1-synthetic", "dd.dirty": "0"})
    head = "# SYNTHETIC (Phase 27A example, tools/phase27a/make_diag_examples.py): "
    body = base.split("\n", 2)[2]
    s = {}
    s["healthy"] = ("nothing wrong after 10 minutes", body)
    s["low_stack"] = ("the radio task's stack nearly used up", _set(body, {
        "dd.stk_warn": 1, "dd.stk_min_free": 96, "dd.stk_min_task": "radio", "m17_stack.warn_tasks": 1,
        "m17_stack.min_free": 96, "m17_stack.min_task": "radio", "stk.radio": 96}))
    s["low_heap"] = ("the heap nearly used up", _set(body, {
        "dd.heap_free": 900, "dd.heap_min_free": 700, "dd.heap_largest": 580, "m17_stack.heap_free": 900,
        "m17_stack.heap_min_free": 700}))
    s["audio_exhaustion"] = ("the Audio Test ran out of its 8192-byte memory", _set(body, {
        "atest.state": "error", "atest.last_error": "no_memory", "atest.pool_used": 8192, "atest.errors": 3,
        "atest.overruns": 12, "atest.rec_ms": 16000}))
    s["unexpected_restart"] = ("a watchdog restart with a crash record", _set(body, {
        "dd.uptime_s": 95, "dd.reset": "watchdog", "dd.prev_uptime_ms": 7215000, "dd.crash": 1,
        "dd.crash_kind": 1, "dd.crash_task": "ui"}))
    s["missing_fields"] = ("a partial answer: one view missing, keys missing", _set(
        _drop_view(body, "m17_diag_audio"), {}, drop=("dd.heap_min_free", "dd.batt_mv", "dd.batt_pct",
                                                      "stk.gps", "atest.codec_max_us", "atest.pool_used")))
    return {k: (why, head + why + "\n# Made from invented values. NOT a radio reading\n" + t) for k, (why, t) in s.items()}


def build() -> dict[pathlib.Path, str]:
    dd = _devdiag()
    files: dict[pathlib.Path, str] = {}
    index = ["# Phase 27A synthetic diagnostics examples (SYNTHETIC)", "",
             "Invented snapshots of an `m17link-preview` radio read by the real collector code. **None is a radio "
             "reading.** Regenerate with `python tools/phase27a/make_diag_examples.py`.", "",
             "| Example | What it shows | Overall | Answers | Summary | Report |", "|---|---|---|---|---|---|"]
    for name, (why, text) in scenarios().items():
        s = dd.parse_text(text, kind="SYNTHETIC", source=f"phase27a:{name}", label=name, collected=WHEN)
        d = OUT / name
        files[d / "answers.txt"] = text
        files[d / "snapshot.json"] = dd.json.dumps(s, indent=1, ensure_ascii=False) + "\n"
        files[d / "summary.txt"] = dd.summary_text(s)
        files[d / "report.html"] = dd.render_html(s)
        index.append(f"| `{name}` | {why} | **{s['overall']}** | [answers]({name}/answers.txt) | "
                     f"[summary]({name}/summary.txt) | [report]({name}/report.html) |")
    files[OUT / "README.md"] = "\n".join(index) + "\n"
    return files


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    files = build()
    bad = [p for p, t in files.items() if not p.is_file() or p.read_text(encoding="utf-8") != t]
    if a.check:
        for p in bad:
            print(f"differs: {p.relative_to(ROOT)}")
        print("diagnostics examples up to date" if not bad else "run tools/phase27a/make_diag_examples.py")
        return 1 if bad else 0
    for p, t in files.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(t)
    print(f"wrote {len(files)} files under {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
