#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""C1a operator report: the no-RF codec bench and the resource readings, as a readable pass/fail page.

The tool measures nothing. It reads values the operator saved from the radio (RadioFoundry's debug link:
``rfoundry_debug.py m17 bench`` and ``view --section m17_cal/m17_c16/tasks/watchdog/m17link``, or a Studio Health
JSONL/CSV export). It checks them against the pass conditions in docs/release/RXTX_OPERATOR_TEST_PLAN.md (C1a, C2, C3,
C4) and prints a Markdown report.

    python tools/diagnostics/c1a_report.py bench.txt tasks.txt --sha256 <image sha> -o c1a_report.md

Inputs can be ``key=value`` lines, a JSON object or JSONL (the last record wins), or a Health CSV (the last row).
Later files override earlier ones. Cycle counts are converted at --tick-hz. The default is 84 MHz:
RadioFoundry's ``hal_cycles`` runs at half the 168 MHz CPU clock (docs/spec/m17.md 10.1). The report says which rate
it used.

Exit status: 0 C1a passed; 1 a check failed (stop and report); 2 required values are missing.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import sys
from dataclasses import dataclass
from typing import Dict, List, Optional

HALF_MS = 20.0                      # the audio task runs one 20 ms half at a time: the real deadline
REF_C1600_CRC = 0xDF13A4AB          # c2.c1600_dec_crc of the host tests (test plan C1a)
DEFAULT_TICK_HZ = 84_000_000

# alternative names: the debug link's view, the Health page and Studio's export
ALIASES = {
    "audio_free": ["c2.audio_free", "health.stack_free.audio", "tasks.audio.free", "audio_free"],
    "heap_min_free": ["health.heap_min_free", "tasks.heap_min_free", "heap_min_free"],
    "late": ["m17link.c1600_late", "health.deadline_misses", "c1600_late"],
    "wd_gap": ["health.watchdog_max_gap_ms", "watchdog.max_gap_ms", "max_gap_ms"],
    "underruns": ["health.audio_underruns"],
    "overruns": ["health.audio_overruns"],
    "ring_drops": ["health.ring_drops", "m17link.ring_drops"],
    "stack_min_free": ["health.stack_min_free"],
    "sha256": ["sha256", "image_sha256", "health.sha256"],
    "firmware": ["health.firmware", "build.git", "firmware"],
}

QUEUES = [  # (high-water key, capacity, drop key)
    ("apps.slot_ring_hwm", 16, "apps.slots_dropped", "voice+data slot ring (receiver -> UI)"),
    ("apps.pkt_ring_hwm", 2, "apps.pkts_dropped", "packet ring (receiver -> UI)"),
    ("apps.vd_txq_hwm", 4, "apps.tx_refused", "VD TX queue (UI -> audio)"),
]


def parse_text(text: str) -> Dict[str, str]:
    text = text.strip()
    if not text:
        return {}
    if text[0] in "{[":
        try:
            obj = json.loads(text)
            if isinstance(obj, list):
                obj = obj[-1] if obj else {}
            return {str(k): str(v) for k, v in obj.items()}
        except ValueError:
            pass
        out: Dict[str, str] = {}
        for line in text.splitlines():           # JSONL: the last record wins, key by key
            line = line.strip()
            if line.startswith("{"):
                try:
                    out.update({str(k): str(v) for k, v in json.loads(line).items()})
                except ValueError:
                    continue
        return out
    first = text.splitlines()[0]
    if "," in first and "=" not in first:
        rows = list(csv.DictReader(io.StringIO(text)))
        return {k: str(v) for k, v in rows[-1].items()} if rows else {}
    out = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _num(v: Optional[str]) -> Optional[float]:
    if v is None or v in ("", "-"):
        return None
    try:
        n = float(int(v, 0)) if v.lower().startswith("0x") else float(v)
        return n if math.isfinite(n) else None
    except (ValueError, OverflowError):
        return None


@dataclass
class Check:
    step: str
    what: str
    value: str
    limit: str
    verdict: str        # PASS, FAIL, MISSING, INFO

    def row(self) -> str:
        return f"| {self.step} | {self.what} | {self.value} | {self.limit} | **{self.verdict}** |"


class Report:
    def __init__(self, values: Dict[str, str], tick_hz: float, margin_pct: float, sha256: str = ""):
        self.v = values
        self.tick_hz = tick_hz
        self.margin_pct = margin_pct
        self.sha256 = sha256 or self.get("sha256") or ""
        self.checks: List[Check] = []
        self.rate_note = False

    def get(self, name: str) -> Optional[str]:
        for k in ALIASES.get(name, [name]):
            if k in self.v and self.v[k] not in ("", "-"):
                return self.v[k]
        return None

    def ms(self, cycles: Optional[float]) -> Optional[float]:
        return None if cycles is None else cycles / self.tick_hz * 1000.0

    def add(self, *a) -> None:
        self.checks.append(Check(*a))

    def run(self) -> "Report":
        limit = HALF_MS * (1.0 - self.margin_pct / 100.0)
        crc = _num(self.v.get("c2.c1600_dec_crc"))
        self.add("C1a", "1600 decode CRC (radio = PC?)", "-" if crc is None else f"0x{int(crc):08x}",
                 f"0x{REF_C1600_CRC:08x}", "MISSING" if crc is None else "PASS" if crc == REF_C1600_CRC else "FAIL")
        for key, what, gate in (("c2.c1600_dec_cycles", "1600 decode, peak per 20 ms half", True),
                                ("c2.c1600_ns0", "1600 first half, scheduler held (IRQs enabled)", False),
                                ("c2.c1600_ns1", "1600 second half, scheduler held (IRQs enabled)", False),
                                ("c2.c1600_dec_mean", "1600 decode, mean per half", False),
                                ("c2.c1600_enc_cycles", "1600 encode, peak per half (bench, no RF)", False),
                                ("c2.c1600_enc_mean", "1600 encode, mean per half", False),
                                ("c2.dec_cycles", "3200 decode, peak (reference)", False)):
            t = self.ms(_num(self.v.get(key)))
            if t is None or t <= 0:
                self.add("C1a", what, "-", f"< {limit:.1f} ms" if gate else "-", "MISSING" if gate else "INFO")
                continue
            val = f"{t:.2f} ms ({t / HALF_MS * 100:.0f} % of 20 ms; {int(_num(self.v[key]))} cycles)"
            if gate:
                self.add("C1a", what, val, f"< {limit:.1f} ms ({self.margin_pct:.0f} % margin)",
                         "PASS" if t < limit else "FAIL")
            else:
                self.add("C1a", what, val, "-", "INFO")
        for key, stage in (("dq40", "dequantization"), ("env40", "spectral envelope"),
                           ("syn40", "background and synthesis")):
            duration = self.ms(_num(self.v.get("c2." + key)))
            if duration is not None:
                self.add("DSP", stage, f"{duration:.3f} ms per 40 ms frame",
                         "scheduled replay, includes interruptions", "INFO")
        self.diagnose(limit)
        late = _num(self.get("late"))
        self.add("C1b", "deadline misses (late halves)", "-" if late is None else f"{int(late)}", "0",
                 "INFO" if late is None else "PASS" if late == 0 else "FAIL")
        af = _num(self.get("audio_free"))
        self.add("C2", "audio task stack free", "-" if af is None else f"{int(af)} B of 6,144",
                 ">= 1,024 B (static check: 1,620 B)", "MISSING" if af is None else "PASS" if af >= 1024 else "FAIL")
        for k in sorted(x for x in self.v if x.startswith("health.stack_free.")):
            n = _num(self.v[k])
            self.add("C2", f"stack free: {k.rsplit('.', 1)[1]}", "-" if n is None else f"{int(n)} B", "> 0",
                     "INFO" if n is None else "PASS" if n > 0 else "FAIL")
        heap = _num(self.get("heap_min_free"))
        self.add("C3", "heap, least free", "-" if heap is None else f"{int(heap)} B", "> 2,048 B",
                 "MISSING" if heap is None else "PASS" if heap > 2048 else "FAIL")
        gap = _num(self.get("wd_gap"))
        self.add("C4", "watchdog: longest gap between kicks", "-" if gap is None else f"{int(gap)} ms",
                 "no reset (compare with C0)", "INFO")
        for name, what in (("underruns", "audio underruns"), ("overruns", "audio overruns"),
                           ("ring_drops", "KISS ring drops")):
            n = _num(self.get(name))
            self.add("C4", what, "-" if n is None else f"{int(n)}", "no growth beyond C0", "INFO")
        for hwm, cap, drop, what in QUEUES:
            h, d = _num(self.v.get(hwm)), _num(self.v.get(drop))
            if h is None and d is None:
                continue
            self.add("C4", f"queue: {what}", f"deepest {'-' if h is None else int(h)}/{cap}; "
                     f"{'-' if d is None else int(d)} dropped/refused", "nothing dropped in receive",
                     "INFO" if d is None or drop == "apps.tx_refused" else "PASS" if d == 0 else "FAIL")
        return self

    def diagnose(self, limit: float) -> None:
        """The m17_c16 breakdown (firmware overlay 0100, m17link-c1a): INFO rows only. The gate stays the scheduled
        peak above; these say why it is what it is (own decode time vs time other tasks took)."""
        v = self.v
        rate = _num(v.get("c16.cyc_ms"))
        if rate is not None and rate > 0:
            dev = (rate * 1000.0 - self.tick_hz) / self.tick_hz * 100.0
            self.rate_note = abs(dev) > 2.0
            self.add("DIAG", "counter rate measured on the radio (hal_cycles vs hal_micros)",
                     f"{rate * 1000.0 / 1e6:.3f} MHz ({dev:+.1f} % vs the rate used)", "within 2 % of --tick-hz",
                     "INFO" if not self.rate_note else "CHECK")
        rows = (("c16.cold", "first half after decoder init (cold)"),
                ("c16.h0_max", "longest warm first half"), ("c16.h1_max", "longest second half"),
                ("c16.p50", "median half"), ("c16.p90", "P90 half"), ("c16.p95", "P95 half"),
                ("c16.own_max", "longest half, own time (other tasks' time removed)"),
                ("c16.own_mean", "mean half, own time"),
                ("c16.stolen_max", "most time other tasks took inside one half"),
                ("c16.steal_longest", "longest single absence inside a half"),
                ("c16.steal_slice", "longest single run of one task in it"))
        for key, what in rows:
            t = self.ms(_num(v.get(key)))
            if t is not None:
                self.add("DIAG", what, f"{t:.2f} ms", "-", "INFO")
        for key, what in (("c16.preempted", "halves another task ran inside (of 40)"),
                          ("c16.switches", "times another task ran inside a half"),
                          ("c16.over16", "halves over 16 ms, wall"), ("c16.own_over16", "halves over 16 ms, own"),
                          ("c16.over20", "halves over 20 ms (deadline), wall"),
                          ("c16.miss_run", "longest run of consecutive halves over 20 ms")):
            n = _num(v.get(key))
            if n is not None:
                self.add("DIAG", what, f"{int(n)}", "-", "INFO")
        if v.get("c16.steal_by") not in (None, "", "-"):
            self.add("DIAG", "task behind the longest absence", v["c16.steal_by"], "-", "INFO")
        if v.get("c16.hist"):
            self.add("DIAG", "halves by wall time (<10,10-12,12-14,14-16,16-18,18-20,20-22,>=22 ms)", v["c16.hist"],
                     "-", "INFO")
        wall, own = self.ms(_num(v.get("c2.c1600_dec_cycles"))), self.ms(_num(v.get("c16.own_max")))
        if wall is None or own is None:
            return
        if wall < limit:
            why = "the scheduled peak is inside the margin"
        elif own < limit:
            by = v.get("c16.steal_by") or "another task"
            why = (f"the decode itself fits ({own:.2f} ms own); the peak is time other tasks took inside the half "
                   f"(longest absence by {by}). Look at task priorities and time slicing before the codec")
        else:
            why = (f"the decode alone exceeds the margin ({own:.2f} ms own time): the codec (or flash cache "
                   "misses) is too slow; preemption is not the cause")
        self.add("DIAG", "diagnosis", why, "-", "INFO")

    def verdict(self) -> str:
        gating = [c for c in self.checks if c.step in ("C1a", "C2", "C3") and c.verdict in ("PASS", "FAIL", "MISSING")]
        if any(c.verdict == "FAIL" for c in self.checks):
            return "FAIL"
        if any(c.verdict == "MISSING" for c in gating):
            return "INCOMPLETE"
        return "PASS"

    def markdown(self) -> str:
        v = self.verdict()
        lines = [
            "# C1a codec bench and resources: operator report",
            "",
            f"**Result: {v}**" + {"FAIL": " (stop here and report the values; 1600 stays off the radio)",
                                  "INCOMPLETE": " (required values are missing: read them and run again)",
                                  "PASS": " (C1a passed; continue with C1b on receive only)"}[v],
            "",
            f"- Image SHA-256: `{self.sha256 or 'NOT GIVEN (add --sha256)'}`",
            f"- Firmware: `{self.get('firmware') or '-'}`",
            f"- Cycle rate used: {self.tick_hz / 1e6:g} MHz (RadioFoundry hal_cycles; change with --tick-hz)",
            *(["- **The radio's measured counter rate differs from the rate used by more than 2 %: run again with",
                "  --tick-hz set to the DIAG row's rate.**"] if self.rate_note else []),
            "- Source: values the operator read from the radio and saved. This tool measures nothing. Without",
            "  such a file there is no hardware measurement.",
            "",
            "| Step | Value | Read | Pass condition | Verdict |",
            "|---|---|---|---|---|",
        ]
        lines += [c.row() for c in self.checks]
        lines += ["", "INFO, CHECK and DIAG rows are recorded for comparison with C0 and later steps. They do not decide "
                  "C1a.", ""]
        return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("inputs", nargs="+", help="saved readings (key=value text, JSON/JSONL, Health CSV)")
    ap.add_argument("--sha256", default="", help="the installed image's SHA-256")
    ap.add_argument("--tick-hz", type=float, default=DEFAULT_TICK_HZ, help="hal_cycles rate (default 84e6)")
    ap.add_argument("--margin-pct", type=float, default=20.0, help="margin under 20 ms agreed beforehand (default 20)")
    ap.add_argument("-o", "--output", help="write the report here (default: stdout)")
    ap.add_argument("--json", action="store_true", help="print the checks as JSON instead of Markdown")
    a = ap.parse_args(argv)
    if not math.isfinite(a.tick_hz) or a.tick_hz <= 0 or not 0 <= a.margin_pct < 100:
        ap.error("tick rate must be finite and positive and margin must be in [0, 100)")
    values: Dict[str, str] = {}
    for p in a.inputs:
        with open(p, "rb") as f:
            raw = f.read()
            if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
                values.update(parse_text(raw.decode("utf-16")))
            else:
                values.update(parse_text(raw.decode("utf-8-sig")))
    r = Report(values, a.tick_hz, a.margin_pct, a.sha256).run()
    out = (json.dumps({"verdict": r.verdict(), "checks": [c.__dict__ for c in r.checks]}, indent=1)
           if a.json else r.markdown())
    if a.output:
        with open(a.output, "w", encoding="utf-8") as f:
            f.write(out + "\n")
    else:
        print(out)
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}[r.verdict()]


if __name__ == "__main__":
    sys.exit(main())
