#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""devdiag: the Phase 26A device diagnostics collector (Windows 11 / Python 3.12, also Linux and WSL).

READ ONLY. This tool never flashes, never keys a transmitter, never writes a setting, the codeplug or the external
flash, never resets the radio and never reads memory by address. It opens a serial port only in `collect`, only for a
port the operator names with --port, only after the operator confirms, and then only through RadioFoundry's debug
client (rfoundry_debug.py) with an ALLOWLIST of six read requests (ALLOWED_REQUESTS). Of each answer it keeps only the
documented keys of those sections (docs/phase26a/TELEMETRY_SCHEMA.md); everything else is dropped and counted. It
uploads nothing: every output is a local file.

    devdiag.py demo [--scenario NAME|all]       SYNTHETIC snapshots from the fixtures, and a before/after comparison
    devdiag.py ports                            serial port names (nothing is opened)
    devdiag.py collect --port COMn [--client PATH] [--label TEXT] [--yes]   read the radio (asks before connecting)
    devdiag.py parse FILE [--kind K]            a saved answer (text) to a snapshot
    devdiag.py compare BEFORE.json AFTER.json   what changed between two snapshots
    devdiag.py report SNAPSHOT.json             the HTML and text report of a snapshot again
    devdiag.py open [PATH]                      open a report (the newest when no path is given)
    devdiag.py check                            Python, pyserial, the debug client: what collect would need
    devdiag.py stress [--cycles N]              the parser on 10,000+ synthetic and damaged answers (SYNTHETIC)

Results go to tools/device-diagnostics/results/<UTC time>_<command>/ unless --out names a folder: snapshot.json,
summary.txt and report.html (the offline dashboard with this snapshot in it). Kinds: SYNTHETIC (invented values),
HARDWARE (read from a radio by `collect`), FILE (a text someone saved: not verified by this tool).
Exit status: 0 done; 1 the snapshot shows a FAIL (or a comparison a regression); 2 bad input or a blocked step.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import pathlib
import platform
import re
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIXTURES = HERE / "fixtures"
RESULTS = HERE / "results"
DASHBOARD = HERE / "dashboard.html"
DEFAULT_CLIENT = ROOT / "firmware" / "_work" / "pr" / "tools" / "rfoundry_debug.py"

TOOL_VERSION = "1.0.0"
SCHEMA = "m17link.devdiag.v1"
FW_SCHEMAS = (1,)                 # dd.schema values this tool reads in full
STACK_SCHEMAS = (1,)              # m17_stack.schema values
WARN_BYTES = 128                  # stack: below this a task has eaten into the static check's margin
FAIL_BYTES = 64                   # RadioFoundry's own HIL floor
HEAP_WARN_BYTES = 1024            # M17L_DIAG_HEAP_LOW
MAX_ANSWER = 64 * 1024            # the largest answer kept from one request (a section is at most 1 KiB)
MAX_LINE = 200

PORT_RE = re.compile(r"^(COM[1-9][0-9]{0,2}|/dev/tty[A-Za-z0-9._-]{1,32})$")
KV_RE = re.compile(r"^\s*([A-Za-z_][\w.\-]*)\s*=\s*(.*?)\s*$")
NAME_RE = re.compile(r"^[A-Za-z0-9 ._+\-/]{0,40}$")

# The only debug-client requests this tool sends. Anything else is refused before a process starts
ALLOWED_REQUESTS = (("version",),
                    ("view", "--section", "m17_diag"), ("view", "--section", "m17_diag_audio"),
                    ("view", "--section", "m17_diag_err"), ("view", "--section", "m17_stack"),
                    ("view", "--section", "tasks"), ("view", "--section", "m17_diag_atest"))
# Which keys each section may contribute (a key of another prefix in its answer is dropped)
SECTION_PREFIXES = {"m17_diag": ("dd.",), "m17_diag_audio": ("da.",), "m17_diag_err": ("de.",),
                    "m17_stack": ("m17_stack.", "stk."), "tasks": ("tasks.",),
                    "m17_diag_atest": ("dat.", "atest.")}

# ---- the documented fields (docs/phase26a/TELEMETRY_SCHEMA.md) -------------------------------------------------------
# key: (kind) with kind int, str, hex or special. A key not listed here is dropped
DD_KEYS = {
    "dd.built": "int", "dd.schema": "int", "dd.module": "str", "dd.level": "int", "dd.synthetic": "int",
    "dd.seq": "int", "dd.fw": "str", "dd.profile": "str", "dd.board": "str", "dd.preset": "str",
    "dd.git_time": "int", "dd.build_id": "hex", "dd.dirty": "int", "dd.uptime_s": "int", "dd.wraps": "int",
    "dd.reset": "str", "dd.reset_why": "int", "dd.prev_uptime_ms": "int", "dd.crash": "int", "dd.crash_kind": "int",
    "dd.crash_task": "str", "dd.heap_total": "int", "dd.heap_free": "int", "dd.heap_min_free": "int",
    "dd.heap_largest": "int", "dd.heap_allocs": "int", "dd.heap_frees": "int", "dd.stk_count": "int",
    "dd.stk_warn": "int", "dd.stk_min_free": "int", "dd.stk_min_task": "str", "dd.batt_mv": "int",
    "dd.batt_pct": "int", "dd.batt_level": "int", "dd.charging": "int", "dd.gps_present": "int",
    "dd.gps_enabled": "int", "dd.gps_running": "int", "dd.gps_fix": "int", "dd.gps_sats": "int",
    "dd.gps_fix_age_ms": "int", "dd.nmea_bad": "int", "dd.msgs": "special", "dd.err": "special",
    "dd.err_sev": "int", "dd.busy": "int",
}
DA_KEYS = {
    "da.built": "int", "da.schema": "int", "da.seq": "int", "da.audio_iface": "int", "da.audio_src": "int",
    "da.audio_present": "hex", "da.codec": "int", "da.test": "int", "da.enc_us_avg": "int", "da.enc_us_peak": "int",
    "da.dec_us_avg": "int", "da.dec_us_peak": "int", "da.enc_cyc": "int", "da.dec_cyc": "int", "da.peak_us": "int",
    "da.buf": "special", "da.underruns": "int", "da.overruns": "int", "da.saturations": "int", "da.late": "int",
}
DE_KEYS = {"de.built": "int", "de.schema": "int", "de.seq": "int", "de.err.count": "int", "de.err.total": "int",
           "de.err.dropped": "int", "de.err.evicted": "int", "de.err.saturated": "int"}
DE_ENTRY_RE = re.compile(r"^de\.e([0-9]{1,2})$")
STACK_KEYS = {"m17_stack.built", "m17_stack.schema", "m17_stack.units", "m17_stack.valid", "m17_stack.count",
              "m17_stack.untracked", "m17_stack.zero", "m17_stack.warn_below", "m17_stack.warn_tasks",
              "m17_stack.reads", "m17_stack.warn_reads", "m17_stack.invalid_reads", "m17_stack.margin_build",
              "m17_stack.min_free", "m17_stack.min_task", "m17_stack.heap_free", "m17_stack.heap_min_free",
              "m17_stack.irq_free"}
TASKS_KEYS = {"tasks.count", "tasks.untracked", "tasks.min_free", "tasks.min_task", "tasks.heap_free",
              "tasks.heap_min_free", "tasks.irq_free"}
# Section 53: the Audio Test's telemetry v1 (Phase 22C, IR-22C-3), its 22 keys as the Audio Test names them
DAT_KEYS = {"dat.built", "dat.schema", "dat.seq", "dat.keys", "dat.dropped"}
ATEST_NAMED = {"state": {"disabled", "idle", "acquiring", "ready", "meter", "recording", "processing", "recorded",
                         "playing", "stopping", "error"},
               "mode": {"none", "alaw", "3200", "1600", "pcm16"}, "play": {"original", "3200", "1600", "?"},
               "source": {"mic", "test_signal"},
               "last_error": {"none", "busy", "no_session", "no_mic", "no_memory", "codec", "empty", "timeout",
                              "preempted", "state", "arg", "disabled"}}
ATEST_NUMBERS = ("version", "level", "pool_bytes", "pool_used", "codec_last_us", "codec_max_us", "codec_avg_us",
                 "saturated", "out_clipped", "underruns", "overruns", "blocks", "sessions", "cycles", "errors",
                 "rec_ms", "cap_ms")
ATEST_KEYS = tuple(f"atest.{k}" for k in ("version", "level", "state", "mode", "play", "source", "last_error",
                                           "pool_bytes", "pool_used", "codec_last_us", "codec_max_us",
                                           "codec_avg_us", "saturated", "out_clipped", "underruns", "overruns",
                                           "blocks", "sessions", "cycles", "errors", "rec_ms", "cap_ms"))
ATEST_TLM_VERSIONS = (1,)
TASK_NAME_RE = re.compile(r"^[A-Za-z0-9_]{1,15}$")

RESET_WHY = {0: "none", ord("S"): "software (other)", ord("D"): "debug link reboot", ord("K"): "debug link key run",
             ord("P"): "programming port", ord("E"): "settings reset", ord("C"): "crash restart"}
CRASH_KIND = {1: "CPU fault", 2: "stack overflow", 3: "out of heap", 4: "assertion", 5: "hang (watchdog)",
              6: "stall", 7: "link watch"}
BATT_LEVEL = {0: "ok", 1: "low", 2: "critical"}
CODEC = {1: "Codec 2 3200", 2: "Codec 2 1600"}
AUDIO_TEST = {0: "idle", 1: "recording", 2: "processing", 3: "playing", 4: "done", 5: "error"}
AUDIO_SRC = {0: "none", 1: "voice engine counters", 2: "audio self-test provider"}
SUBSYS = {1: "system", 2: "memory", 3: "stack", 4: "audio", 5: "codec", 6: "gps", 7: "battery", 8: "radio",
          9: "messages", 10: "ui", 11: "diagnostics"}
SEVERITY = {0: "info", 1: "warning", 2: "error"}
# The meanings of the codes the snapshot derives itself (ERROR_LOG.md); other modules' codes are shown as numbers
ERROR_MEANING = {(1, 1): "reset by the watchdog", (1, 2): "reset by low supply (brownout)",
                 (1, 3): "a crash record from before this start", (2, 1): "free heap below 1024 B",
                 (3, 1): "a task's stack below 128 B free", (4, 1): "audio underruns", (4, 2): "audio overruns",
                 (4, 3): "audio saturation", (5, 1): "codec frames late", (6, 1): "bad NMEA sentences",
                 (7, 1): "battery low", (7, 2): "battery critical", (11, 1): "a counter went backwards (restart)"}
DA_BITS = {"codec": 0x1, "enc_us": 0x2, "dec_us": 0x4, "enc_cyc": 0x8, "dec_cyc": 0x10, "peak_us": 0x20,
           "buf": 0x40, "underruns": 0x80, "overruns": 0x100, "saturations": 0x200, "late": 0x400, "test": 0x800}

PASS, WARN, FAIL, UNKNOWN = "PASS", "WARN", "FAIL", "UNKNOWN"


# ---- helpers ---------------------------------------------------------------------------------------------------------

def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def out_dir(name: str, given: str | None) -> pathlib.Path:
    d = pathlib.Path(given) if given else RESULTS / (dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_"
                                                     + name)
    d.mkdir(parents=True, exist_ok=True)
    return d


def clean_text(v: str) -> str:
    """A value as it may appear in a report: printable ASCII, bounded"""
    return "".join(c for c in v if 32 <= ord(c) < 127)[:MAX_LINE]


def to_int(v: str | None, hexa: bool = False) -> int | None:
    if v is None or v == "-" or v == "":
        return None
    try:
        n = int(v, 16) if hexa else int(v, 10)
    except ValueError:
        return None
    return n if 0 <= n <= 0xFFFFFFFF else None


def to_str(v: str | None) -> str | None:
    if v is None or v == "-":
        return None
    v = clean_text(v)
    return v if NAME_RE.match(v) else None


def pair(v: str | None) -> tuple[int | None, int | None]:
    if v is None or v == "-" or "/" not in v:
        return None, None
    a, _, b = v.partition("/")
    return to_int(a), to_int(b)


# ---- parsing (pure; host tested) -------------------------------------------------------------------------------------

def split_answer(text: str) -> tuple[dict, dict]:
    """Every key=value line of a saved answer, by the section its prefix belongs to. Lines that are no key=value
    (headers, comments, noise) are ignored. Returns (sections, stats)"""
    secs: dict[str, dict] = {k: {} for k in SECTION_PREFIXES}
    stats = {"lines": 0, "kept": 0, "dropped_keys": 0, "dropped_names": [], "duplicates": 0}
    for raw in text[:MAX_ANSWER * 6].splitlines():
        stats["lines"] += 1
        m = KV_RE.match(raw[:MAX_LINE * 2])
        if not m:
            continue
        key, val = m.group(1), m.group(2)
        if key in ("ms", "section"):
            continue        # the debug link's own framing of each answer
        sec = next((s for s, pre in SECTION_PREFIXES.items() if key.startswith(pre)), None)
        if sec is None or not allowed_key(sec, key):
            stats["dropped_keys"] += 1
            if len(stats["dropped_names"]) < 20:
                stats["dropped_names"].append(clean_text(key)[:40])
            continue
        if key in secs[sec]:
            stats["duplicates"] += 1    # the later one wins: a newer reading of the same key
        secs[sec][key] = val[:MAX_LINE]
        stats["kept"] += 1
    return secs, stats


def allowed_key(sec: str, key: str) -> bool:
    if sec == "m17_diag":
        return key in DD_KEYS
    if sec == "m17_diag_audio":
        return key in DA_KEYS
    if sec == "m17_diag_err":
        return key in DE_KEYS or bool(DE_ENTRY_RE.match(key))
    if sec == "m17_stack":
        return key in STACK_KEYS or (key.startswith("stk.") and bool(TASK_NAME_RE.match(key[4:])))
    if sec == "m17_diag_atest":
        return key in DAT_KEYS or key in ATEST_KEYS
    if sec == "tasks":
        return key in TASKS_KEYS or (key.startswith("tasks.free.") and bool(TASK_NAME_RE.match(key[11:])))
    return False


def judge_task(free: int | None) -> str:
    if free is None:
        return UNKNOWN
    return FAIL if free < FAIL_BYTES else WARN if free < WARN_BYTES else PASS


def build_snapshot(secs: dict, *, kind: str, source: str, label: str | None = None,
                   collected: str | None = None, version_line: str | None = None,
                   unavailable: dict | None = None) -> dict:
    """The snapshot (schema m17link.devdiag.v1) of the parsed sections. Unknown stays null; nothing is guessed"""
    dd, da, de, st, tk = (secs.get(k, {}) for k in ("m17_diag", "m17_diag_audio", "m17_diag_err", "m17_stack",
                                                       "tasks"))
    notes: list[str] = []
    unavailable = dict(unavailable or {})

    def gi(d, k):
        return to_int(d.get(k), DD_KEYS.get(k) == "hex" or DA_KEYS.get(k) == "hex")

    fw_schema = gi(dd, "dd.schema")
    if not dd:
        compat = "NO_DATA"
        notes.append("no m17_diag section: the image was built without device diagnostics "
                     "(CONFIG_M17LINK_DEVDIAG=0), or the answer is not one")
    elif dd.get("dd.built") != "1":
        compat = "NO_DATA"
        notes.append("m17_diag says it is not built")
    elif fw_schema in FW_SCHEMAS:
        compat = "OK"
    elif fw_schema is not None and fw_schema > max(FW_SCHEMAS):
        compat = "PARTIAL"
        notes.append(f"firmware schema {fw_schema} is newer than this tool reads ({max(FW_SCHEMAS)}): "
                     "known fields only; update the tool")
    else:
        compat = "UNSUPPORTED"
        notes.append(f"firmware schema {fw_schema} is not one this tool reads")
    if dd.get("dd.busy") == "1":
        notes.append("the radio was taking another snapshot: m17_diag was busy (ask again)")
    usable = compat in ("OK", "PARTIAL")
    if not usable:
        dd = {}
    for name, d, key in (("m17_diag_audio", da, "da.schema"), ("m17_diag_err", de, "de.schema")):
        if d and to_int(d.get(key)) not in FW_SCHEMAS:
            notes.append(f"{name}: schema {clean_text(str(d.get(key)))[:16]} not read")
            d.clear()
    seqs = {to_int(x) for x in (dd.get("dd.seq"), da.get("da.seq"), de.get("de.seq")) if x not in (None, "-")}
    if len(seqs) > 1:
        notes.append("the sections come from different snapshots (sequence numbers differ): read together again "
                     "for one consistent picture")

    level = gi(dd, "dd.level")
    synthetic = gi(dd, "dd.synthetic")
    if synthetic == 1 and kind == "HARDWARE":
        notes.append("the firmware marked this snapshot synthetic")
        kind = "SYNTHETIC"
    git_time = gi(dd, "dd.git_time")
    build_id = gi(dd, "dd.build_id")
    identity = {
        "product": "DM32-M17-Link",
        "firmware": to_str(dd.get("dd.fw")),
        "commit": None if build_id is None else f"{build_id:08x}",
        "dirty": gi(dd, "dd.dirty"),
        "profile": to_str(dd.get("dd.profile")),
        "board": to_str(dd.get("dd.board")),
        "preset": to_str(dd.get("dd.preset")),
        "build_time_utc": None if git_time is None else
        dt.datetime.fromtimestamp(git_time, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "diag_module": to_str(dd.get("dd.module")),
        "firmware_schema": fw_schema,
        "level": level,
        "level_name": {1: "minimal", 2: "full"}.get(level) if level is not None else None,
        "synthetic": synthetic,
        "version_line": version_line,
    }
    up = gi(dd, "dd.uptime_s")
    uptime = {"seconds": up, "wraps": gi(dd, "dd.wraps"), "text": fmt_uptime(up), "sequence": gi(dd, "dd.seq")}
    why = gi(dd, "dd.reset_why")
    ck = gi(dd, "dd.crash_kind")
    reset = {"cause": to_str(dd.get("dd.reset")), "requested_by": RESET_WHY.get(why, None if why is None else "other"),
             "previous_uptime_ms": gi(dd, "dd.prev_uptime_ms"), "crash_record": gi(dd, "dd.crash"),
             "crash_kind": None if ck is None else CRASH_KIND.get(ck, f"kind {ck}"),
             "crash_task": to_str(dd.get("dd.crash_task"))}
    ht, hf, hm = gi(dd, "dd.heap_total"), gi(dd, "dd.heap_free"), gi(dd, "dd.heap_min_free")
    memory = {"heap_total_b": ht, "heap_free_b": hf, "heap_min_free_b": hm,
              "heap_largest_free_block_b": gi(dd, "dd.heap_largest"), "heap_allocations": gi(dd, "dd.heap_allocs"),
              "heap_frees": gi(dd, "dd.heap_frees"),
              "heap_peak_used_pct": None if not ht or hm is None or hm > ht else round(100.0 * (ht - hm) / ht, 1),
              "source": "runtime (FreeRTOS heap_4)" if hf is not None else None,
              "state": UNKNOWN if hm is None else (WARN if hm < HEAP_WARN_BYTES else PASS),
              "allocation_failures": "not counted: an allocation failure stops the radio with a crash record "
                                     "(crash kind 'out of heap')"}
    stacks = stacks_part(dd, st, tk, notes)
    bl = gi(dd, "dd.batt_level")
    battery = {"voltage_mv": gi(dd, "dd.batt_mv"), "percent": gi(dd, "dd.batt_pct"),
               "level": None if bl is None else BATT_LEVEL.get(bl, f"level {bl}"),
               "charging": gi(dd, "dd.charging"),
               "note": "percent is the firmware's estimate from voltage (not calibrated per battery); "
                       "charging state is not reported by this radio's HAL"}
    gps = {"present": gi(dd, "dd.gps_present"), "enabled": gi(dd, "dd.gps_enabled"),
           "running": gi(dd, "dd.gps_running"), "fix": gi(dd, "dd.gps_fix"), "satellites": gi(dd, "dd.gps_sats"),
           "fix_age_ms": gi(dd, "dd.gps_fix_age_ms"), "nmea_bad": gi(dd, "dd.nmea_bad"),
           "coordinates": "never collected"}
    (ib, ic), (sb, sc) = msgs_pair(dd.get("dd.msgs"))
    messages = {"inbox": ib, "inbox_capacity": ic, "sent": sb, "sent_capacity": sc,
                "contents": "never collected"}
    audio = audio_part(da)
    errors = errors_part(dd, de)
    audio_test = atest_part(secs.get("m17_diag_atest", {}), notes)
    snap = {
        "schema": SCHEMA, "tool_version": TOOL_VERSION, "kind": kind, "source": source,
        "label": clean_text(label)[:60] if label else None,
        "collected_utc": collected or now_utc(),
        "compat": {"state": compat, "firmware_schema": fw_schema, "tool_reads": list(FW_SCHEMAS), "notes": notes},
        "sections": {s: ("read" if secs.get(s) else unavailable.get(s, "absent")) for s in SECTION_PREFIXES},
        "identity": identity, "uptime": uptime, "reset": reset, "memory": memory, "stacks": stacks,
        "battery": battery, "gps": gps, "messages": messages, "audio": audio, "audio_test": audio_test, "errors": errors,
        "privacy": {"coordinates": False, "message_contents": False, "callsigns": False, "audio": False,
                    "raw_memory": False, "crash_registers": False},
    }
    snap["overall"] = overall(snap)
    snap["unknown_fields"] = unknown_fields(snap)
    return snap


def msgs_pair(v):
    if v is None or v == "-" or "," not in v:
        return (None, None), (None, None)
    a, _, b = v.partition(",")
    return pair(a), pair(b)


def fmt_uptime(s: int | None) -> str | None:
    if s is None:
        return None
    d, r = divmod(s, 86400)
    h, r = divmod(r, 3600)
    m, sec = divmod(r, 60)
    return f"{d}d {h:02d}:{m:02d}:{sec:02d}"


def stacks_part(dd: dict, st: dict, tk: dict, notes: list) -> dict:
    per: dict[str, int] = {}
    src = None
    if st.get("m17_stack.built") == "1":
        sch = to_int(st.get("m17_stack.schema"))
        units = st.get("m17_stack.units")
        if sch not in STACK_SCHEMAS or units != "bytes":
            notes.append(f"m17_stack schema {sch} / units {clean_text(str(units))[:16]} not read (this tool reads schema 1 in bytes)")
        else:
            per = {k[4:]: n for k, v in st.items() if k.startswith("stk.") and (n := to_int(v)) is not None}
            src = "m17_stack"
    if not per and tk:
        per = {k[11:]: n for k, v in tk.items() if k.startswith("tasks.free.") and (n := to_int(v)) is not None}
        src = "tasks" if per else None
    tasks = [{"task": n, "min_free_b": v, "state": judge_task(v)} for n, v in sorted(per.items(), key=lambda x: x[1])]
    mf = to_int(dd.get("dd.stk_min_free"))
    if tasks:
        mf_all = tasks[0]["min_free_b"]
        mt = tasks[0]["task"]
    else:
        mf_all, mt = mf, to_str(dd.get("dd.stk_min_task"))
    states = [t["state"] for t in tasks] or [judge_task(mf_all)]
    state = FAIL if FAIL in states else WARN if WARN in states else UNKNOWN if UNKNOWN in states else PASS
    return {"units": "bytes", "source": src, "tracked_tasks": to_int(dd.get("dd.stk_count")) or
            to_int(st.get("m17_stack.count")) or to_int(tk.get("tasks.count")),
            "warn_tasks": to_int(dd.get("dd.stk_warn")), "min_free_b": mf_all, "min_task": mt,
            "irq_free_b": to_int(st.get("m17_stack.irq_free")) or to_int(tk.get("tasks.irq_free")),
            "tasks": tasks, "state": state, "warn_below_b": WARN_BYTES, "fail_below_b": FAIL_BYTES,
            "note": "the lowest free stack each task has had since start (high-water mark, FreeRTOS). A high-water "
                    "mark is what was seen, not a proof that no path goes deeper: the build's static check "
                    "(make stack-check, the stack gate) stays the bound"}


def audio_part(da: dict) -> dict:
    if not da or da.get("da.built") != "1":
        return {"available": False, "note": "the full level (CONFIG_M17LINK_DEVDIAG=2) reports audio"}
    present = to_int(da.get("da.audio_present"), True) or 0
    out = {"available": True, "interface": to_int(da.get("da.audio_iface")),
           "source": AUDIO_SRC.get(to_int(da.get("da.audio_src")) or 0, "unknown"),
           "present_mask": f"0x{present:04x}"}

    c = to_int(da.get("da.codec"))
    out["codec"] = CODEC.get(c) if c is not None and present & DA_BITS["codec"] else None
    t = to_int(da.get("da.test"))
    out["test_state"] = AUDIO_TEST.get(t) if t is not None and present & DA_BITS["test"] else None
    for name, key, bit in (("enc_us_avg", "da.enc_us_avg", "enc_us"), ("enc_us_peak", "da.enc_us_peak", "enc_us"),
                           ("dec_us_avg", "da.dec_us_avg", "dec_us"), ("dec_us_peak", "da.dec_us_peak", "dec_us"),
                           ("enc_cycles", "da.enc_cyc", "enc_cyc"), ("dec_cycles", "da.dec_cyc", "dec_cyc"),
                           ("peak_us", "da.peak_us", "peak_us"), ("underruns", "da.underruns", "underruns"),
                           ("overruns", "da.overruns", "overruns"), ("saturations", "da.saturations", "saturations"),
                           ("late_frames", "da.late", "late")):
        out[name] = to_int(da.get(key)) if present & DA_BITS[bit] else None
    bu, bc = pair(da.get("da.buf")) if present & DA_BITS["buf"] else (None, None)
    out["buffer_used"], out["buffer_capacity"] = bu, bc
    out["units"] = {"*_us_*": "microseconds per 20 ms half-frame", "*_cycles": "CPU cycles per frame",
                    "buffer_*": "frames", "underruns/overruns/saturations/late_frames": "count since start"}
    out["recordings"] = "never collected"
    return out


def atest_part(at: dict, notes: list) -> dict:
    """Section 53: the Audio Test's 22 keys (telemetry v1). Names are checked against the Audio Test's own lists"""
    if not at or at.get("dat.built") != "1":
        return {"available": False, "note": "only in a full-level build that has the Audio Test (overlay 1300)"}
    if to_int(at.get("dat.schema")) not in FW_SCHEMAS:
        notes.append(f"m17_diag_atest: schema {clean_text(str(at.get('dat.schema')))[:16]} not read")
        return {"available": False, "note": "schema not read"}
    out: dict = {"available": True, "keys_given": to_int(at.get("dat.keys")), "keys_dropped": to_int(at.get("dat.dropped"))}
    for k in ATEST_NUMBERS:
        out[k] = to_int(at.get("atest." + k))
    for k, names in ATEST_NAMED.items():
        v = at.get("atest." + k)
        out[k] = v if v in names else None
    if out["version"] is not None and out["version"] not in ATEST_TLM_VERSIONS:
        notes.append(f"Audio Test telemetry version {out['version']} is newer than this tool reads (1): known keys only")
    out["units"] = {"*_us": "microseconds per 20 ms block (encode or decode)", "pool_*": "bytes",
                    "rec_ms/cap_ms": "milliseconds", "others": "counts since start"}
    out["recordings"] = "never collected"
    return out


def errors_part(dd: dict, de: dict) -> dict:
    used = total = dropped = None
    v = dd.get("dd.err")
    if v and v.count(",") == 2:
        a, b, c = v.split(",")
        used, total, dropped = to_int(a), to_int(b), to_int(c)
    ms = to_int(dd.get("dd.err_sev"))
    out = {"used": used, "capacity": 16, "total": total, "dropped": dropped,
           "max_severity": None if ms is None else SEVERITY.get(ms, f"severity {ms}"),
           "evicted": to_int(de.get("de.err.evicted")), "saturated": to_int(de.get("de.err.saturated")),
           "entries": [], "entries_read": bool(de)}
    if de:
        out["used"] = to_int(de.get("de.err.count")) if out["used"] is None else out["used"]
        out["total"] = to_int(de.get("de.err.total")) if out["total"] is None else out["total"]
        out["dropped"] = to_int(de.get("de.err.dropped")) if out["dropped"] is None else out["dropped"]
        rows = []
        for k, v in de.items():
            m = DE_ENTRY_RE.match(k)
            if not m:
                continue
            parts = v.split(",")
            if len(parts) != 6:
                continue
            nums = [to_int(p) for p in parts]
            if any(n is None for n in nums):
                continue
            t, first, sub, code, sev, count = nums
            rows.append((int(m.group(1)), {"last_seen_s": t, "first_seen_s": None if first == 65535 else first,
                                           "subsystem": SUBSYS.get(sub, f"subsystem {sub}"), "code": code,
                                           "severity": SEVERITY.get(sev, f"severity {sev}"), "count": count,
                                           "meaning": ERROR_MEANING.get((sub, code))}))
        out["entries"] = [r for _, r in sorted(rows, key=lambda x: x[0])][:16]
    return out


def overall(s: dict) -> str:
    if s["compat"]["state"] in ("NO_DATA", "UNSUPPORTED"):
        return UNKNOWN
    st = [s["stacks"]["state"], s["memory"]["state"]]
    if s["battery"]["level"] in ("low", "critical"):
        st.append(WARN)
    if s["reset"]["crash_record"] == 1:
        st.append(WARN)
    if s["errors"]["max_severity"] == "error":
        st.append(WARN)
    # Phase 27A: the Audio Test's last attempt failed for a reason other than the operator (PTT preempts it, busy
    # is a refusal of a second start); and a full-level radio that left a view unanswered (a partial snapshot)
    if s["audio_test"].get("available") and s["audio_test"].get("last_error") not in (None, "none", "preempted", "busy"):
        st.append(WARN)
    if s["identity"]["level"] == 2 and s["sections"].get("m17_diag_audio") != "read":
        st.append(WARN)
    if FAIL in st:
        return FAIL
    if WARN in st:
        return WARN
    return PASS


def unknown_fields(s: dict) -> list[str]:
    out = []
    for part in ("identity", "uptime", "reset", "memory", "stacks", "battery", "gps", "messages", "audio",
                 "audio_test"):
        for k, v in s[part].items():
            if v is None:
                out.append(f"{part}.{k}")
    return out


def parse_text(text: str, *, kind: str, source: str, label: str | None = None, collected: str | None = None) -> dict:
    secs, stats = split_answer(text)
    snap = build_snapshot(secs, kind=kind, source=source, label=label, collected=collected)
    snap["parse"] = stats
    return snap


# ---- comparison (pure) -----------------------------------------------------------------------------------------------

def compare(a: dict, b: dict) -> dict:
    """What changed from snapshot a (before) to b (after). Regressions are flagged, never hidden"""
    rows, flags = [], []

    def num(path, s):
        cur = s
        for p in path.split("."):
            cur = cur.get(p) if isinstance(cur, dict) else None
        return cur

    for path, label, worse in (("uptime.seconds", "uptime (s)", None),
                               ("memory.heap_free_b", "heap free (B)", "down"),
                               ("memory.heap_min_free_b", "heap lowest free (B)", "down"),
                               ("stacks.min_free_b", "lowest free stack (B)", "down"),
                               ("battery.voltage_mv", "battery (mV)", None),
                               ("battery.percent", "battery (%)", None),
                               ("errors.total", "error events", "up"), ("errors.dropped", "error events lost", "up"),
                               ("audio.underruns", "audio underruns", "up"), ("audio.late_frames", "codec late", "up"),
                               ("gps.nmea_bad", "bad NMEA", "up"),
                               ("audio_test.errors", "Audio Test errors", "up"),
                               ("audio_test.saturated", "Audio Test saturated samples", "up"),
                               ("audio_test.underruns", "Audio Test underruns", "up")):
        va, vb = num(path, a), num(path, b)
        d = None if va is None or vb is None or isinstance(va, str) else vb - va
        flag = bool(d and worse and ((worse == "down" and d < 0) or (worse == "up" and d > 0)))
        rows.append({"field": path, "label": label, "before": va, "after": vb, "delta": d, "worse": flag})
    ta = {t["task"]: t["min_free_b"] for t in a["stacks"]["tasks"]}
    tb = {t["task"]: t["min_free_b"] for t in b["stacks"]["tasks"]}
    for n in sorted(set(ta) | set(tb)):
        d = None if n not in ta or n not in tb else tb[n] - ta[n]
        rows.append({"field": f"stacks.task.{n}", "label": f"stack {n} lowest free (B)", "before": ta.get(n),
                     "after": tb.get(n), "delta": d, "worse": bool(d and d < 0)})
    ia, ib = a["identity"], b["identity"]
    if (ia["firmware"], ia["commit"], ia["profile"]) != (ib["firmware"], ib["commit"], ib["profile"]):
        flags.append("the firmware or profile differs between the two snapshots: compare with care")
    ua, ub = a["uptime"]["seconds"], b["uptime"]["seconds"]
    if ua is not None and ub is not None and ub < ua:
        flags.append("the radio restarted between the two snapshots (uptime went down): counters started again")
    if a["kind"] != b["kind"]:
        flags.append(f"different kinds: {a['kind']} before, {b['kind']} after")
    if b["overall"] == FAIL and a["overall"] != FAIL:
        flags.append("the after snapshot FAILs")
    regress = [r for r in rows if r["worse"]]
    return {"schema": SCHEMA + ".compare", "tool_version": TOOL_VERSION, "compared_utc": now_utc(),
            "before": {"label": a.get("label"), "kind": a["kind"], "collected_utc": a["collected_utc"],
                       "overall": a["overall"], "identity": ia},
            "after": {"label": b.get("label"), "kind": b["kind"], "collected_utc": b["collected_utc"],
                      "overall": b["overall"], "identity": ib},
            "rows": rows, "notes": flags, "worse_count": len(regress),
            "state": FAIL if b["overall"] == FAIL else WARN if regress or flags else PASS,
            "note": "a value that got worse is shown, not judged: a lower high-water mark after more use is normal "
                    "until it nears the limits"}


# ---- output ----------------------------------------------------------------------------------------------------------

def summary_text(s: dict) -> str:
    i, u, m, st, b, g, ms, au, e = (s[k] for k in ("identity", "uptime", "memory", "stacks", "battery", "gps",
                                                    "messages", "audio", "errors"))

    def v(x, unit=""):
        return "unknown" if x is None else f"{x}{unit}"
    lines = [f"DM32-M17-Link device diagnostics ({s['kind']})  overall: {s['overall']}",
             f"collected {s['collected_utc']}  source {s['source']}" + (f"  label {s['label']}" if s["label"] else ""),
             f"compatibility: {s['compat']['state']} (firmware schema {v(s['compat']['firmware_schema'])}, "
             f"tool {TOOL_VERSION})"]
    lines += [f"  note: {n}" for n in s["compat"]["notes"]]
    lines += ["",
              f"firmware   {v(i['firmware'])}  commit {v(i['commit'])}{'+' if i['dirty'] == 1 else ''}  "
              f"profile {v(i['profile'])}  built {v(i['build_time_utc'])}",
              f"hardware   {v(i['board'])}  preset {v(i['preset'])}  diagnostics {v(i['diag_module'])} "
              f"level {v(i['level_name'])}",
              f"uptime     {v(u['text'])}  last reset {v(s['reset']['cause'])}"
              + (f"  crash record: {s['reset']['crash_kind']} in {v(s['reset']['crash_task'])}"
                 if s["reset"]["crash_record"] == 1 else ""),
              f"heap       free {v(m['heap_free_b'], ' B')}  lowest {v(m['heap_min_free_b'], ' B')} of "
              f"{v(m['heap_total_b'], ' B')}  [{m['state']}]",
              f"stacks     lowest {v(st['min_free_b'], ' B')} ({v(st['min_task'])})  [{st['state']}]  "
              f"source {v(st['source'])}"]
    for t in st["tasks"]:
        lines.append(f"             {t['task']:<10} {t['min_free_b']:>6} B  {t['state']}")
    lines += [f"battery    {v(b['voltage_mv'], ' mV')}  {v(b['percent'], ' %')}  {v(b['level'])}  "
              f"charging {v(b['charging'])}",
              f"gps        present {v(g['present'])} enabled {v(g['enabled'])} fix {v(g['fix'])} "
              f"satellites {v(g['satellites'])} fix age {v(g['fix_age_ms'], ' ms')}  (no coordinates)",
              f"messages   inbox {v(ms['inbox'])}/{v(ms['inbox_capacity'])} sent {v(ms['sent'])}/"
              f"{v(ms['sent_capacity'])}  (no contents)"]
    if au.get("available"):
        lines.append(f"audio      {v(au['codec'])}  enc {v(au['enc_us_avg'])}/{v(au['enc_us_peak'])} us  dec "
                     f"{v(au['dec_us_avg'])}/{v(au['dec_us_peak'])} us  underruns {v(au['underruns'])} late "
                     f"{v(au['late_frames'])}")
    else:
        sec = s["sections"].get("m17_diag_audio")
        lines.append("audio      not reported (minimal level)" if s["identity"]["level"] != 2 else
                     f"audio      NOT ANSWERED by a full-level radio (m17_diag_audio: {sec}): a partial snapshot")
    at = s["audio_test"]
    if at.get("available"):
        lines.append(f"audio test {v(at['state'])} mode {v(at['mode'])} last error {v(at['last_error'])}  codec "
                     f"{v(at['codec_avg_us'])}/{v(at['codec_max_us'])} us  cycles {v(at['cycles'])} errors "
                     f"{v(at['errors'])}  (telemetry v{v(at['version'])}, no audio)")
    lines.append(f"errors     {v(e['used'])}/{e['capacity']} entries, {v(e['total'])} events, {v(e['dropped'])} lost"
                 f", worst {v(e['max_severity'])}")
    for r in e["entries"]:
        lines.append(f"             t={r['last_seen_s']}s {r['subsystem']}/{r['code']} {r['severity']} x{r['count']}"
                     + (f"  {r['meaning']}" if r["meaning"] else ""))
    lines += ["", f"unknown ({len(s['unknown_fields'])}): " + (", ".join(s["unknown_fields"]) or "none")]
    return "\n".join(lines) + "\n"


def compare_text(c: dict) -> str:
    lines = [f"DM32-M17-Link diagnostics comparison  state: {c['state']}",
             f"before {c['before']['collected_utc']} ({c['before']['kind']}, {c['before']['overall']})  "
             f"after {c['after']['collected_utc']} ({c['after']['kind']}, {c['after']['overall']})"]
    lines += [f"  note: {n}" for n in c["notes"]]
    for r in c["rows"]:
        d = "" if r["delta"] is None else f"{r['delta']:+d}"
        lines.append(f"  {r['label']:<28} {str(r['before']):>10} -> {str(r['after']):>10}  {d:>8}"
                     + ("  WORSE" if r["worse"] else ""))
    return "\n".join(lines) + "\n"


def render_html(data: dict) -> str:
    """The offline dashboard with this snapshot or comparison in it (no network, no script from elsewhere)"""
    page = DASHBOARD.read_text(encoding="utf-8")
    blob = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")    # no tag can end the data block
    marker = '<script type="application/json" id="embedded">null</script>'
    if marker not in page:
        raise SystemExit("dashboard.html has no embedded-data slot")
    return page.replace(marker, f'<script type="application/json" id="embedded">{blob}</script>')


def write_snapshot(d: pathlib.Path, s: dict, stem: str = "snapshot") -> None:
    (d / f"{stem}.json").write_text(json.dumps(s, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (d / f"{stem}_summary.txt" if stem != "snapshot" else d / "summary.txt").write_text(summary_text(s),
                                                                                       encoding="utf-8")
    (d / f"{stem}_report.html" if stem != "snapshot" else d / "report.html").write_text(render_html(s),
                                                                                        encoding="utf-8")


def write_compare(d: pathlib.Path, c: dict) -> None:
    (d / "compare.json").write_text(json.dumps(c, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (d / "compare.txt").write_text(compare_text(c), encoding="utf-8")
    (d / "compare.html").write_text(render_html(c), encoding="utf-8")


def load_snapshot(p: pathlib.Path) -> dict:
    try:
        s = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SystemExit(f"{p}: not a readable snapshot ({e})")
    if not isinstance(s, dict) or s.get("schema") != SCHEMA:
        raise SystemExit(f"{p}: not a {SCHEMA} snapshot (schema {s.get('schema') if isinstance(s, dict) else '?'})")
    return s


# ---- the radio (collect) ---------------------------------------------------------------------------------------------

def hold(port: str, purpose: str):
    """The port, held against the other programs of this computer (contract C3) while the client has it. Imported only here: everything
    offline works from a copy of this folder, and a copy without the lock opens no port."""
    sys.path.insert(0, str(ROOT / "tools/diagnostics"))
    try:
        import port_lock
    except ImportError:
        raise RuntimeError(f"{port} was not opened: tools/diagnostics and the SDK are not beside this tool") from None
    finally:
        sys.path.pop(0)
    return port_lock.hold(port, purpose)


def client_keeps_the_lock() -> dict:
    m = sys.modules.get("port_lock")            # imported by hold only
    return m.client_keeps_the_lock() if m else {}


def run_client(client: pathlib.Path, port: str, req: tuple, timeout: float) -> tuple[int, str]:
    if tuple(req) not in ALLOWED_REQUESTS:
        raise SystemExit(f"refused: {' '.join(req)} is not a read request this tool may send")
    try:
        r = subprocess.run([sys.executable, str(client), "--port", port, *req], capture_output=True, text=True,
                           timeout=timeout, errors="replace", **client_keeps_the_lock())
        if len(r.stdout) > MAX_ANSWER:
            return 125, ""      # far more than a section can be: not an answer to trust
        return r.returncode, r.stdout
    except subprocess.TimeoutExpired:
        return 124, ""
    except OSError as e:
        return 127, clean_text(str(e))


def collect_prereq(port: str | None, client: pathlib.Path) -> str | None:
    if not port or not PORT_RE.match(port):
        return "name the radio's serial port with --port (for example --port COM4); `devdiag.py ports` lists them"
    if client.name != "rfoundry_debug.py" or not client.is_file():
        return f"RadioFoundry's debug client not found ({client}); pass --client PATH\\tools\\rfoundry_debug.py"
    return None


def collect(port: str, client: pathlib.Path, *, timeout: float = 10.0, label: str | None = None) -> dict:
    """Send the allowlisted requests in order; keep only the documented keys. One failed request makes that
    section 'unavailable', never a guess"""
    answers, unavailable, version_line = [], {}, None
    for req in ALLOWED_REQUESTS:
        rc, out = run_client(client, port, req, timeout)
        if req == ("version",):
            if rc == 0:
                first = next((ln for ln in out.splitlines() if ln.strip()), "")
                version_line = clean_text(first)[:120] or None
            continue
        sec = req[2]
        if rc != 0:
            unavailable[sec] = {124: "timeout", 125: "answer too large", 127: "client did not start"}.get(rc,
                                                                                                         f"error {rc}")
            if rc in (124, 127) and sec == "m17_diag":
                # the radio did not answer the first view: stop, do not keep knocking
                for r2 in ALLOWED_REQUESTS[2:]:
                    unavailable[r2[2]] = "skipped (no answer)"
                break
            continue
        answers.append(f"## view {sec}\n{out}")
    secs, stats = split_answer("\n".join(answers))
    snap = build_snapshot(secs, kind="HARDWARE", source="serial", label=label, version_line=version_line,
                          unavailable=unavailable)
    snap["parse"] = stats
    return snap


def confirm(port: str, assume_yes: bool) -> bool:
    print("devdiag collect is READ ONLY. It will send exactly these requests to the radio on", port + ":")
    for r in ALLOWED_REQUESTS:
        print("   ", " ".join(r))
    print("It never flashes, transmits, changes a setting, writes the flash or reads memory by address.")
    if assume_yes:
        return True
    if not sys.stdin or not sys.stdin.isatty():
        print("Not confirmed: run it from a console and type READ, or pass --yes.")
        return False
    try:
        return input("Type READ to connect, anything else to stop: ").strip() == "READ"
    except EOFError:
        return False


# ---- commands --------------------------------------------------------------------------------------------------------

def scenarios() -> list[str]:
    return sorted(p.stem for p in FIXTURES.glob("*.txt"))


def cmd_demo(a) -> int:
    d = out_dir("demo", a.out)
    names = scenarios() if a.scenario == "all" else [a.scenario]
    for n in names:
        p = FIXTURES / f"{n}.txt"
        if not p.is_file():
            print(f"no scenario {n}; have: {', '.join(scenarios())}")
            return 2
        s = parse_text(p.read_text(encoding="utf-8"), kind="SYNTHETIC", source=f"demo:{n}", label=n,
                       collected="2026-01-01T00:00:00Z")
        write_snapshot(d, s, n)
        print(f"  {n:<16} {s['overall']:<7} ({s['kind']})")
    if {"healthy_before", "healthy_after"} <= set(names):
        c = compare(load_snapshot(d / "healthy_before.json"), load_snapshot(d / "healthy_after.json"))
        write_compare(d, c)
        print(f"  comparison       {c['state']}")
    print(f"demo: SYNTHETIC values only, not a radio reading  ({d})")
    return 0


def cmd_ports(a) -> int:
    try:
        from serial.tools import list_ports
    except ImportError:
        print("pyserial is missing: run INSTALL_DIAGNOSTICS.bat (or install_diagnostics.sh)")
        return 2
    ports = sorted(p.device for p in list_ports.comports())
    print("\n".join(ports) if ports else "no serial ports")
    return 0


def cmd_collect(a) -> int:
    client = pathlib.Path(a.client) if a.client else DEFAULT_CLIENT
    why = collect_prereq(a.port, client)
    if why:
        print(f"collect: BLOCKED: {why}")
        return 2
    if not confirm(a.port, a.yes):
        print("collect: stopped before connecting (nothing was sent)")
        return 2
    t0 = time.monotonic()
    try:
        with hold(a.port, "devdiag collect"):
            s = collect(a.port, client, timeout=a.timeout, label=a.label)
    except RuntimeError as e:
        print(f"collect: BLOCKED: {e}")
        return 2
    d = out_dir("collect", a.out)
    s["collect_seconds"] = round(time.monotonic() - t0, 2)
    write_snapshot(d, s)
    print(summary_text(s))
    print(f"collect: {s['overall']} ({s['kind']})  ({d})")
    return 1 if s["overall"] == FAIL else 0


def cmd_parse(a) -> int:
    p = pathlib.Path(a.file)
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        print(f"parse: cannot read {p}: {e}")
        return 2
    s = parse_text(text, kind=a.kind, source="file", label=a.label or p.stem)
    d = out_dir("parse", a.out)
    write_snapshot(d, s)
    print(summary_text(s))
    print(f"parse: {s['overall']} ({s['kind']})  ({d})")
    return 1 if s["overall"] == FAIL else 0


def cmd_compare(a) -> int:
    c = compare(load_snapshot(pathlib.Path(a.before)), load_snapshot(pathlib.Path(a.after)))
    d = out_dir("compare", a.out)
    write_compare(d, c)
    print(compare_text(c))
    print(f"compare: {c['state']}  ({d})")
    return 1 if c["state"] == FAIL else 0


def cmd_report(a) -> int:
    s = load_snapshot(pathlib.Path(a.snapshot))
    d = out_dir("report", a.out)
    write_snapshot(d, s)
    print(f"report: ({d})")
    return 0


def newest_report() -> pathlib.Path | None:
    if not RESULTS.is_dir():
        return None
    files = sorted(RESULTS.glob("*/*.html"), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def cmd_open(a) -> int:
    p = pathlib.Path(a.path) if a.path else newest_report()
    if p is not None and p.is_dir():
        p = next(iter(sorted(p.glob("*.html"))), None)
    if p is None or not p.exists():
        p = DASHBOARD
    print(f"opening {p}")
    if a.print_only or os.environ.get("M17_NO_OPEN") == "1":	# unattended runs (CI) open nothing
        return 0
    try:
        if platform.system() == "Windows":
            os.startfile(str(p))  # type: ignore[attr-defined]  # noqa: S606
        else:
            subprocess.run(["xdg-open" if platform.system() == "Linux" else "open", str(p)], check=False)
    except OSError as e:
        print(f"could not open it ({e}); open the file in a browser")
        return 2
    return 0


def cmd_check(a) -> int:
    ok = sys.version_info >= (3, 10)
    print(f"python   {platform.python_version()} {platform.architecture()[0]}  {'OK' if ok else 'too old (3.10+)'}")
    try:
        import serial  # noqa: F401
        print("pyserial OK (needed only by collect)")
    except ImportError:
        print("pyserial missing (needed only by collect): run INSTALL_DIAGNOSTICS.bat")
    client = pathlib.Path(a.client) if a.client else DEFAULT_CLIENT
    print(f"client   {client}  {'found' if client.is_file() else 'not found (needed only by collect)'}")
    print(f"fixtures {len(scenarios())} synthetic scenarios  dashboard {'OK' if DASHBOARD.is_file() else 'MISSING'}")
    return 0 if ok and DASHBOARD.is_file() else 2


def mutate(text: str, rnd) -> str:
    """A damaged answer: what a cut cable, a noisy line or an older/newer firmware can give"""
    lines = text.splitlines()
    op = rnd.randrange(9)
    if op == 0 and lines:
        return "\n".join(lines[:rnd.randrange(len(lines))])                  # cut short
    if op == 1:
        return "".join(chr(rnd.randrange(256)) for _ in range(rnd.randrange(400)))   # noise
    if op == 2:
        return text.replace("dd.schema=1", f"dd.schema={rnd.choice([0, 2, 7, 255])}")   # version mismatch
    if op == 3 and lines:
        i = rnd.randrange(len(lines))
        lines[i] = lines[i].split("=")[0] + "=" + rnd.choice(["-", "", "x", "-5", "99999999999", "1,2", "a/b"])
        return "\n".join(lines)
    if op == 4:
        return text + "\n" + "\n".join(f"de.e{k}=1,1,1,1,1,1" for k in range(rnd.randrange(40)))  # too many entries
    if op == 5:
        return text.replace("dd.uptime_s=", "dd.uptime_s=4294967295\n#")   # counter at its top
    if op == 6:
        return "\n".join(rnd.sample(lines, len(lines))) if lines else text   # shuffled
    if op == 7:
        return text + "\nevil.key=1\nmem.0x20000000=deadbeef\nr0=12345678\n"   # keys outside the schema
    return text


def cmd_stress(a) -> int:
    """SYNTHETIC: the parser and the reports on fixtures and damaged answers, a.cycles times"""
    import random
    import tracemalloc
    rnd = random.Random(a.seed)
    base = [(FIXTURES / f"{n}.txt").read_text(encoding="utf-8") for n in scenarios()]
    tracemalloc.start()
    t0 = time.perf_counter()
    largest = errors = 0
    states: dict[str, int] = {}
    mem_at = []
    prev = None
    for i in range(a.cycles):
        t = base[i % len(base)]
        if i % 3:
            t = mutate(t, rnd)
        try:
            s = parse_text(t, kind="SYNTHETIC", source="stress", collected="2026-01-01T00:00:00Z")
            j = json.dumps(s)
            summary_text(s)
            if prev is not None and i % 50 == 0:
                compare(prev, s)
            prev = s
        except Exception as e:  # noqa: BLE001  any exception is a finding
            errors += 1
            if errors < 5:
                print(f"cycle {i}: {type(e).__name__}: {e}")
            continue
        largest = max(largest, len(j))
        states[s["compat"]["state"]] = states.get(s["compat"]["state"], 0) + 1
        if i % max(1, a.cycles // 10) == 0:
            mem_at.append(tracemalloc.get_traced_memory()[0])
    dur = time.perf_counter() - t0
    cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    res = {"kind": "SYNTHETIC/HOST", "cycles": a.cycles, "exceptions": errors, "seconds": round(dur, 3),
           "us_per_cycle": round(dur * 1e6 / max(1, a.cycles), 1), "largest_snapshot_json_bytes": largest,
           "compat_states": states, "traced_memory_bytes_samples": mem_at, "traced_memory_end": cur,
           "traced_memory_peak": peak,
           "memory_stable": len(mem_at) < 3 or mem_at[-1] <= mem_at[1] + 64 * 1024}
    print(json.dumps(res))
    if a.out:
        pathlib.Path(a.out).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    return 0 if errors == 0 and res["memory_stable"] else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="devdiag", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("demo", help="SYNTHETIC snapshots from the fixtures")
    p.add_argument("--scenario", default="all")
    p.add_argument("--out")
    sub.add_parser("ports", help="serial port names (nothing is opened)")
    p = sub.add_parser("collect", help="read the radio (read only; asks first)")
    p.add_argument("--port")
    p.add_argument("--client")
    p.add_argument("--label")
    p.add_argument("--timeout", type=float, default=10.0)
    p.add_argument("--yes", action="store_true", help="the operator has confirmed (scripts)")
    p.add_argument("--out")
    p = sub.add_parser("parse", help="a saved answer to a snapshot")
    p.add_argument("file")
    p.add_argument("--kind", default="FILE", choices=("FILE", "SYNTHETIC", "HARDWARE"))
    p.add_argument("--label")
    p.add_argument("--out")
    p = sub.add_parser("compare", help="two snapshots")
    p.add_argument("before")
    p.add_argument("after")
    p.add_argument("--out")
    p = sub.add_parser("report", help="the reports of a snapshot again")
    p.add_argument("snapshot")
    p.add_argument("--out")
    p = sub.add_parser("open", help="open a report")
    p.add_argument("path", nargs="?")
    p.add_argument("--print-only", action="store_true")
    p = sub.add_parser("check", help="what collect would need")
    p.add_argument("--client")
    p = sub.add_parser("stress", help="SYNTHETIC stability run of the parser")
    p.add_argument("--cycles", type=int, default=10000)
    p.add_argument("--seed", type=int, default=26)
    p.add_argument("--out")
    a = ap.parse_args(argv)
    if a.cmd is None:
        a = ap.parse_args(["demo"])     # no command: the offline demo, never the radio
    return {"demo": cmd_demo, "ports": cmd_ports, "collect": cmd_collect, "parse": cmd_parse,
            "compare": cmd_compare, "report": cmd_report, "open": cmd_open, "check": cmd_check,
            "stress": cmd_stress}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
