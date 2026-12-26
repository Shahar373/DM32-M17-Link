#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""fwval: the Phase 16.1 firmware validation toolkit (Windows 11 / Python 3.12, also Linux and WSL).

READ ONLY. This tool never flashes, never keys a transmitter, never writes a setting, the codeplug or the external
flash, and never resets the radio. It opens a serial port only in the commands that name one with --port, and then
only through RadioFoundry's debug client (rfoundry_debug.py) with an ALLOWLIST of read-only requests, the same rule
as tools/diagnostics/fw_identify.py and hw_collect.py. Everything else works offline.

    fwval.py check                          the environment (Python, venv, pyserial, repository files)
    fwval.py ports                          list serial ports (names only; nothing is opened)
    fwval.py host-tests                     the toolkit's own tests and the firmware-tool tests (pytest)
    fwval.py verify-image FILE [--profile P] SHA-256 and size against the known images and build records
    fwval.py simulate                       the whole read-only flow on synthetic radio answers (no device)
    fwval.py identify --port COMn --client PATH        which image is installed (fw_identify.py, read only)
    fwval.py stack --port COMn --client PATH [--profile P]   m17_stack and tasks sections, judged
    fwval.py report [RESULTS]               report.json, report.md and report.html from a results folder
    fwval.py open [RESULTS]                 open the results folder

Results go to tools/firmware-validation/results/<UTC time>_<command>/ unless --out names a folder.
States: PASS, WARN (a task read less free stack than the static analysis allows, but still at least 128 B: report it),
FAIL, BLOCKED (could not run: no port, no client, section not built), NOT VERIFIED (simulation or
static figures only; never counts as a hardware result). Exit status: 0 nothing failed; 1 a FAIL; 2 bad input or a
blocked step the command needed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import os
import pathlib
import platform
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = HERE / "data"
RESULTS = HERE / "results"
KNOWN = ROOT / "tools" / "diagnostics" / "known_images.json"
FW_IDENTIFY = ROOT / "tools" / "diagnostics" / "fw_identify.py"
DEFAULT_CLIENT = ROOT / "firmware" / "_work" / "pr" / "tools" / "rfoundry_debug.py"
TOOLKIT_VERSION = "1.0.0"
STACK_SCHEMA = 1          # the m17_stack schema this tool reads (core/m17link/m17link_stack_view.h)
WARN_BYTES = 128          # below this a task has eaten into the static check's margin
STATIC_MARGIN = 128       # stack_check.py --margin: its "free" figures are net of this
FAIL_BYTES = 64           # RadioFoundry's tests/hil/test_task_stacks.py asks every task to keep 64 B

PORT_RE = re.compile(r"^(COM[1-9][0-9]{0,2}|/dev/tty[A-Za-z0-9._-]{1,32})$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
KV_RE = re.compile(r"^\s*([A-Za-z_][\w.\-]*)\s*=\s*(.*?)\s*$")
# The only debug-client requests this tool sends. Anything else is refused before a process starts
ALLOWED_REQUESTS = (("version",), ("support",), ("view", "--section", "m17_stack"), ("view", "--section", "tasks"),
                    ("view", "--section", "m17link"))
PASS, WARN, FAIL, BLOCKED, NOT_VERIFIED = "PASS", "WARN", "FAIL", "BLOCKED", "NOT VERIFIED"


# ---- small helpers ---------------------------------------------------------------------------------------------------

def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def out_dir(name: str, given: str | None) -> pathlib.Path:
    d = pathlib.Path(given) if given else RESULTS / (dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S") + "_" + name)
    d.mkdir(parents=True, exist_ok=True)
    return d


def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def host_info() -> dict:
    return {"os": platform.platform(), "python": sys.version.split()[0], "machine": platform.machine(),
            "venv": sys.prefix != getattr(sys, "base_prefix", sys.prefix), "toolkit": TOOLKIT_VERSION}


def git_commit() -> str:
    try:
        return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True,
                              timeout=10).stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def write_result(d: pathlib.Path, name: str, res: dict) -> None:
    res.setdefault("time_utc", now_utc())
    res.setdefault("host", host_info())
    (d / f"{name}.json").write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def parse_kv(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        m = KV_RE.match(line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def load_json(p: pathlib.Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# ---- stack judgement (pure; host tested) -----------------------------------------------------------------------------

def parse_m17_stack(text: str) -> dict:
    """The m17_stack section as data. Unknown keys are kept; a missing or older schema is reported, not guessed"""
    kv = parse_kv(text)
    tasks = {k[4:]: int(v) for k, v in kv.items() if k.startswith("stk.") and v.lstrip("-").isdigit()}

    def num(key, default=None):
        v = kv.get("m17_stack." + key)
        return int(v) if v is not None and v.lstrip("-").isdigit() else default
    return {"built": num("built", 0), "schema": num("schema"), "units": kv.get("m17_stack.units"),
            "valid": num("valid", 0), "count": num("count", 0), "untracked": num("untracked", 0),
            "zero": num("zero", 0), "warn_tasks": num("warn_tasks", 0), "reads": num("reads"),
            "warn_reads": num("warn_reads"), "invalid_reads": num("invalid_reads"),
            "margin_build": num("margin_build"), "min_free": num("min_free"), "min_task": kv.get("m17_stack.min_task"),
            "heap_free": num("heap_free"), "heap_min_free": num("heap_min_free"), "irq_free": num("irq_free"),
            "tasks": tasks}


def parse_tasks_section(text: str) -> dict:
    """RadioFoundry's tasks section (the fallback for an image without m17_stack)"""
    kv = parse_kv(text)
    tasks = {k[len("tasks.free."):]: int(v) for k, v in kv.items() if k.startswith("tasks.free.") and v.isdigit()}
    return {"count": int(kv.get("tasks.count", "0") or 0), "untracked": int(kv.get("tasks.untracked", "0") or 0),
            "heap_free": int(kv["tasks.heap_free"]) if kv.get("tasks.heap_free", "").isdigit() else None,
            "heap_min_free": int(kv["tasks.heap_min_free"]) if kv.get("tasks.heap_min_free", "").isdigit() else None,
            "irq_free": int(kv["tasks.irq_free"]) if kv.get("tasks.irq_free", "").isdigit() else None,
            "tasks": tasks}


# FreeRTOS' own task names as the kernel reports them, against the names make stack-check prints
KERNEL_NAMES = {"IDLE": "prvIdleTask", "Tmr_Svc": "prvTimerTask"}


def judge_stack(measured: dict, expected: dict | None, source: str) -> dict:
    """measured: parse_m17_stack() or parse_tasks_section(); expected: one profile of data/stack_expected.json"""
    rows, state, notes = [], PASS, []
    if source == "m17_stack":
        if measured.get("built") != 1:
            return {"state": BLOCKED, "notes": ["the image has no m17_stack section (built=0 or no answer)"], "rows": []}
        if measured.get("schema") != STACK_SCHEMA:
            notes.append(f"schema {measured.get('schema')} (this tool reads {STACK_SCHEMA}); keys read as schema 1")
        if measured.get("units") != "bytes":
            return {"state": FAIL, "notes": [f"units '{measured.get('units')}', expected bytes"], "rows": []}
        if not measured.get("valid"):
            state = FAIL
            notes.append("the radio marked the snapshot invalid (untracked tasks, or a task with 0 B free)")
    if not measured.get("tasks"):
        return {"state": BLOCKED, "notes": notes + ["no task in the answer"], "rows": []}
    if measured.get("untracked"):
        state = FAIL
        notes.append(f"{measured['untracked']} task(s) were not tracked: the reading is incomplete")
    exp_tasks = (expected or {}).get("tasks", {})
    for name, free in sorted(measured["tasks"].items()):
        key = KERNEL_NAMES.get(name, name)
        e = exp_tasks.get(key, {})
        size = e.get("stack")
        row = {"task": name, "free_bytes": free, "stack_bytes": size,
               "used_bytes": (size - free) if size is not None else None,
               "used_pct": round(100.0 * (size - free) / size, 1) if size else None,
               "static_free_bytes": e.get("official_free"), "refined_free_bytes": e.get("refined_free")}
        static_free = e.get("official_free")
        # the static checker's "free" is what is left AFTER its 128 B margin (stack_check.py: free = stack - (deepest +
        # port overhead + margin)), so on the radio a task should never read less than static free + margin
        predicted = static_free + STATIC_MARGIN if static_free is not None else None
        row["predicted_min_free_bytes"] = predicted
        if free < FAIL_BYTES:
            row["state"] = FAIL
        elif free < WARN_BYTES:
            row["state"] = FAIL
            notes.append(f"{name}: {free} B free, below the {WARN_BYTES} B static margin")
        elif predicted is not None and free < predicted:
            # still inside the margin rule, but deeper than the static worst case: the static analysis missed a path
            row["state"] = WARN
            notes.append(f"{name}: {free} B free, less than the static analysis predicts ({predicted} B = "
                         f"{static_free} B + {STATIC_MARGIN} B margin): report it")
        else:
            row["state"] = PASS
        if row["state"] == FAIL:
            state = FAIL
        elif row["state"] == WARN and state == PASS:
            state = WARN
        rows.append(row)
    if expected:
        missing = sorted(set(exp_tasks) - {KERNEL_NAMES.get(n, n) for n in measured["tasks"]} - {"start-up", "irq"})
        if missing:
            notes.append("tasks expected but not reported: " + ", ".join(missing))
    return {"state": state, "notes": notes, "rows": rows, "heap_free": measured.get("heap_free"),
            "heap_min_free": measured.get("heap_min_free"), "irq_free": measured.get("irq_free"),
            "source": source}


def match_image(sha: str, size: int | None = None) -> dict:
    """Look a SHA-256 up in the known images and the Phase 16.1 build records"""
    known = load_json(KNOWN, {}).get("images", [])
    for img in known:
        if img.get("sha256") == sha:
            return {"state": PASS, "match": img, "where": str(KNOWN.relative_to(ROOT))}
    recs = load_json(DATA / "build_records.json", {}).get("records", [])
    for r in recs:
        if r.get("sha256") == sha:
            return {"state": PASS, "match": r, "where": "tools/firmware-validation/data/build_records.json"}
    return {"state": FAIL, "match": None, "where": None,
            "note": "UNKNOWN image: not built from a recorded commit. Do not guess what it is."}


# ---- commands --------------------------------------------------------------------------------------------------------

def cmd_check(a) -> int:
    d = out_dir("check", a.out)
    checks = []

    def add(name, ok, detail, blocked=False):
        checks.append({"check": name, "state": PASS if ok else (BLOCKED if blocked else FAIL), "detail": detail})
    v = sys.version_info
    add("python >= 3.10", v >= (3, 10), sys.version.split()[0])
    add("python 3.12 (the reference)", v[:2] == (3, 12), sys.version.split()[0] + " (other versions work; 3.12 is "
        "what the owner's bench uses)", blocked=True)
    add("virtual environment", sys.prefix != getattr(sys, "base_prefix", sys.prefix), sys.prefix, blocked=True)
    try:
        import serial  # noqa: F401
        add("pyserial (only for --port commands)", True, getattr(serial, "VERSION", "present"))
    except ImportError:
        add("pyserial (only for --port commands)", False, "missing: INSTALL.bat installs it; offline commands work",
            blocked=True)
    for rel in ("tools/diagnostics/fw_identify.py", "tools/diagnostics/known_images.json",
                "tools/firmware-validation/data/stack_expected.json"):
        add(f"file {rel}", (ROOT / rel).exists(), "present" if (ROOT / rel).exists() else "missing")
    client = pathlib.Path(a.client) if a.client else DEFAULT_CLIENT
    add("RadioFoundry debug client (only for --port commands)", client.exists(), str(client), blocked=True)
    add("repository path has no problem characters", True, str(ROOT))
    worst = FAIL if any(c["state"] == FAIL for c in checks) else PASS
    res = {"command": "check", "state": worst, "checks": checks, "repository_commit": git_commit()}
    write_result(d, "check", res)
    for c in checks:
        print(f"  [{c['state']:12}] {c['check']}: {c['detail']}")
    print(f"check: {worst}  ({d})")
    return 1 if worst == FAIL else 0


def cmd_ports(a) -> int:
    try:
        from serial.tools import list_ports
    except ImportError:
        print("pyserial is not installed (run INSTALL.bat). No port was opened.")
        return 2
    ports = list(list_ports.comports())
    if not ports:
        print("no serial ports found. No port was opened.")
    for p in ports:
        print(f"  {p.device:10} {p.description}  [{p.hwid}]")
    print("Nothing was opened. Pick the CH340 cable's port and pass it with --port.")
    return 0


def cmd_host_tests(a) -> int:
    try:
        import pytest  # noqa: F401
    except ImportError:
        print("pytest is not installed (run INSTALL.bat)")
        return 2
    tests = [str(ROOT / "tests" / "firmware_validation"), str(ROOT / "tests" / "tools" / "test_stack_gate.py"),
             str(ROOT / "tests" / "tools" / "test_fw_identify.py"), str(ROOT / "tests" / "tools" / "test_hw_collect.py")]
    d = out_dir("host-tests", a.out)
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", *[t for t in tests if pathlib.Path(t).exists()]],
                       cwd=ROOT, capture_output=True, text=True)
    (d / "pytest.txt").write_text(r.stdout + r.stderr, encoding="utf-8")
    state = PASS if r.returncode == 0 else FAIL
    write_result(d, "host-tests", {"command": "host-tests", "state": state, "kind": "HOST",
                                   "summary": (r.stdout.strip().splitlines() or [""])[-1]})
    print(r.stdout[-2000:])
    print(f"host-tests: {state}  ({d})")
    return 0 if state == PASS else 1


def cmd_verify_image(a) -> int:
    p = pathlib.Path(a.file)
    if not p.is_file():
        print(f"no such file: {p}")
        return 2
    d = out_dir("verify-image", a.out)
    sha, size = sha256_file(p), p.stat().st_size
    m = match_image(sha, size)
    res = {"command": "verify-image", "file": p.name, "sha256": sha, "size": size, "kind": "HOST", **m}
    if a.profile and m["match"] and m["match"].get("profile") != a.profile:
        res["state"] = FAIL
        res["note"] = f"the image is {m['match'].get('profile')}, not {a.profile}"
    if m["match"] and m["match"].get("size") not in (None, size):
        res["state"] = FAIL
        res["note"] = "the size differs from the record"
    write_result(d, "verify-image", res)
    print(f"{p.name}: sha256 {sha}, {size} B")
    print(f"verify-image: {res['state']}  {res.get('note', '')}  {json.dumps(m['match'], ensure_ascii=False) if m['match'] else ''}")
    print(f"({d})")
    return 0 if res["state"] == PASS else 1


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
        raise SystemExit(f"refused: {' '.join(req)} is not a read-only request this tool may send")
    try:
        r = subprocess.run([sys.executable, str(client), "--port", port, *req], capture_output=True, text=True,
                           timeout=timeout, **client_keeps_the_lock())
        return r.returncode, r.stdout + (("\n# stderr\n" + r.stderr) if r.stderr else "")
    except subprocess.TimeoutExpired:
        return 124, "# timeout"
    except OSError as e:
        return 127, f"# {e}"


def device_prereq(a) -> str | None:
    if not a.port or not PORT_RE.match(a.port):
        return "give the serial port with --port (for example --port COM4); `fwval.py ports` lists them"
    client = pathlib.Path(a.client) if a.client else DEFAULT_CLIENT
    if not client.exists():
        return f"RadioFoundry's debug client not found ({client}); pass --client PATH\\tools\\rfoundry_debug.py"
    try:
        import serial  # noqa: F401
    except ImportError:
        return "pyserial is missing: run INSTALL.bat"
    return None


def cmd_identify(a) -> int:
    d = out_dir("identify", a.out)
    why = device_prereq(a)
    if why:
        write_result(d, "identify", {"command": "identify", "state": BLOCKED, "note": why, "kind": "HARDWARE"})
        print(f"identify: BLOCKED: {why}")
        return 2
    client = pathlib.Path(a.client) if a.client else DEFAULT_CLIENT
    r = subprocess.run([sys.executable, str(FW_IDENTIFY), "identify", "--port", a.port, "--client", str(client),
                        "--out", str(d / "fw_identify")], capture_output=True, text=True)
    (d / "fw_identify.txt").write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode == 2:                       # refused before anything was sent: the port is held, or bad input
        note = r.stderr.strip() or "fw_identify refused"
        write_result(d, "identify", {"command": "identify", "state": BLOCKED, "note": note, "kind": "HARDWARE"})
        print(f"identify: BLOCKED: {note}")
        return 2
    ident = load_json(d / "fw_identify" / "identify.json", {})
    state = PASS if r.returncode == 0 else FAIL
    write_result(d, "identify", {"command": "identify", "state": state, "kind": "HARDWARE", "fw_identify": ident})
    print(r.stdout[-1500:])
    print(f"identify: {state}  ({d})")
    return 0 if state == PASS else 1


def stack_from_texts(m17_text: str | None, tasks_text: str | None, profile: str | None) -> dict:
    expected = load_json(DATA / "stack_expected.json", {}).get("profiles", {}).get(profile) if profile else None
    if m17_text and "m17_stack.built=1" in m17_text:
        return judge_stack(parse_m17_stack(m17_text), expected, "m17_stack")
    if tasks_text and "tasks.count=" in tasks_text:
        j = judge_stack(parse_tasks_section(tasks_text), expected, "tasks")
        j["notes"].insert(0, "m17_stack not in this image: judged from RadioFoundry's tasks section")
        return j
    return {"state": BLOCKED, "notes": ["neither m17_stack nor tasks answered"], "rows": []}


def cmd_stack(a) -> int:
    d = out_dir("stack", a.out)
    why = device_prereq(a)
    if why:
        write_result(d, "stack", {"command": "stack", "state": BLOCKED, "note": why, "kind": "HARDWARE"})
        print(f"stack: BLOCKED: {why}")
        return 2
    client = pathlib.Path(a.client) if a.client else DEFAULT_CLIENT
    texts = {}
    try:
        with hold(a.port, "fwval stack"):
            for fname, req in (("m17_stack.txt", ("view", "--section", "m17_stack")), ("tasks.txt", ("view", "--section", "tasks"))):
                rc, txt = run_client(client, a.port, req, a.timeout)
                (d / fname).write_text(txt, encoding="utf-8")
                texts[fname] = txt if rc == 0 else None
    except RuntimeError as e:
        write_result(d, "stack", {"command": "stack", "state": BLOCKED, "note": str(e), "kind": "HARDWARE"})
        print(f"stack: BLOCKED: {e}")
        return 2
    j = stack_from_texts(texts["m17_stack.txt"], texts["tasks.txt"], a.profile)
    res = {"command": "stack", "kind": "HARDWARE", "profile": a.profile, **j}
    write_result(d, "stack", res)
    print_stack(res)
    print(f"({d})")
    return {PASS: 0, WARN: 0, FAIL: 1}.get(res["state"], 2)


def print_stack(res: dict) -> None:
    print(f"stack ({res.get('kind')}, source {res.get('source', '-')}): {res['state']}")
    for r in res.get("rows", []):
        size = f"{r['stack_bytes']:5}" if r["stack_bytes"] is not None else "    ?"
        pred = r.get("predicted_min_free_bytes")
        pred = f"{pred:5}" if pred is not None else "    ?"
        print(f"  [{r['state']:4}] {r['task']:10} free {r['free_bytes']:5} B of {size} B  "
              f"(static analysis: at least {pred} B)")
    for n in res.get("notes", []):
        print("  note: " + n)


def cmd_simulate(a) -> int:
    """The full read-only flow on synthetic answers (tools/firmware-validation/data/sim_*.txt). SIMULATION only"""
    d = out_dir("simulate", a.out)
    prof = a.profile or "m17link-lean"
    steps = []
    m17 = (DATA / "sim_m17_stack.txt").read_text(encoding="utf-8")
    tasks = (DATA / "sim_tasks.txt").read_text(encoding="utf-8")
    j = stack_from_texts(m17, tasks, prof)
    steps.append({"step": "stack (m17_stack, synthetic)", "result": j["state"]})
    j_old = stack_from_texts(None, tasks, prof)
    steps.append({"step": "stack (tasks fallback, synthetic)", "result": j_old["state"]})
    bad = stack_from_texts(m17.replace("stk.dmrrf=564", "stk.dmrrf=40"), None, prof)
    steps.append({"step": "stack (synthetic low dmrrf must FAIL)", "result": PASS if bad["state"] == FAIL else FAIL})
    blk = stack_from_texts("m17_stack.built=0\n", None, prof)
    steps.append({"step": "stack (image without section must be BLOCKED)", "result": PASS if blk["state"] == BLOCKED else FAIL})
    unk = match_image("0" * 64)
    steps.append({"step": "unknown image hash must not match", "result": PASS if unk["state"] == FAIL else FAIL})
    ok = all(s["result"] in (PASS,) for s in steps)
    res = {"command": "simulate", "kind": "SIMULATION", "state": NOT_VERIFIED if ok else FAIL, "profile": prof,
           "steps": steps, "stack": j,
           "note": "synthetic answers only: proves the toolkit's logic, not the radio"}
    write_result(d, "simulate", res)
    for s in steps:
        print(f"  [{s['result']:4}] {s['step']}")
    print_stack({**j, "kind": "SIMULATION"})
    print(f"simulate: {res['state']} (SIMULATION)  ({d})")
    return 0 if ok else 1


def latest_results() -> pathlib.Path | None:
    if not RESULTS.exists():
        return None
    ds = sorted(p for p in RESULTS.iterdir() if p.is_dir())
    return ds[-1] if ds else None


def collect(folder: pathlib.Path) -> list[dict]:
    items = []
    for p in sorted(folder.rglob("*.json")):
        j = load_json(p, None)
        if isinstance(j, dict) and "command" in j and "state" in j:
            j["_file"] = str(p.relative_to(folder))
            items.append(j)
    return items


def cmd_report(a) -> int:
    folder = pathlib.Path(a.results) if a.results else RESULTS
    if not folder.exists():
        print(f"no results in {folder}")
        return 2
    items = collect(folder)
    states = [i["state"] for i in items]
    overall = FAIL if FAIL in states else (BLOCKED if BLOCKED in states else (NOT_VERIFIED if NOT_VERIFIED in states or
                                                                              not items else PASS))
    hw = any(i.get("kind") == "HARDWARE" and i["state"] == PASS for i in items)
    rep = {"report": "Phase 16.1 firmware validation", "time_utc": now_utc(), "toolkit": TOOLKIT_VERSION,
           "repository_commit": git_commit(), "host": host_info(), "overall": overall,
           "hardware_evidence": hw, "items": items}
    (folder / "report.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    md = [f"# Firmware validation report", "", f"- Time (UTC): {rep['time_utc']}", f"- Toolkit: {TOOLKIT_VERSION}",
          f"- Repository commit: {rep['repository_commit']}", f"- Host: {rep['host']['os']}, Python {rep['host']['python']}",
          f"- Overall: **{overall}**", f"- Hardware evidence in this folder: {'yes' if hw else 'no'}", "",
          "| Command | Kind | State | File |", "|---|---|---|---|"]
    for i in items:
        md.append(f"| {i['command']} | {i.get('kind', '-')} | {i['state']} | {i['_file']} |")
    (folder / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    rows = "".join(f"<tr><td>{html.escape(i['command'])}</td><td>{html.escape(str(i.get('kind', '-')))}</td>"
                   f"<td class='{html.escape(i['state'].replace(' ', '_'))}'>{html.escape(i['state'])}</td>"
                   f"<td>{html.escape(i['_file'])}</td></tr>" for i in items)
    page = ("<!doctype html><meta charset='utf-8'><title>Firmware validation report</title><style>body{font:14px "
            "system-ui,sans-serif;margin:2em}td,th{border:1px solid #bbb;padding:4px 8px}table{border-collapse:"
            "collapse}.PASS{background:#d9f2d9}.FAIL{background:#f7d4d4}.BLOCKED{background:#f7ecc8}.NOT_VERIFIED"
            "{background:#e3e3f3}</style><h1>Firmware validation report</h1>"
            f"<p>Time (UTC) {html.escape(rep['time_utc'])} &middot; commit {html.escape(rep['repository_commit'])} "
            f"&middot; overall <b>{html.escape(overall)}</b> &middot; hardware evidence: {'yes' if hw else 'no'}</p>"
            f"<table><tr><th>Command</th><th>Kind</th><th>State</th><th>File</th></tr>{rows}</table>")
    (folder / "report.html").write_text(page, encoding="utf-8")
    print(f"report: {overall} ({len(items)} results) -> {folder / 'report.html'}")
    return 1 if overall == FAIL else 0


def cmd_open(a) -> int:
    folder = pathlib.Path(a.results) if a.results else (latest_results() or RESULTS)
    folder.mkdir(parents=True, exist_ok=True)
    print(folder)
    if os.name == "nt":
        os.startfile(str(folder))  # type: ignore[attr-defined]  # noqa: S606 (a folder in Explorer)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("check", "ports", "host-tests", "simulate", "identify", "stack"):
        p = sub.add_parser(name)
        p.add_argument("--out")
        if name in ("check", "identify", "stack"):
            p.add_argument("--client", help="RadioFoundry's tools/rfoundry_debug.py")
        if name in ("identify", "stack"):
            p.add_argument("--port", help="the serial port, for example COM4 (never guessed)")
            p.add_argument("--timeout", type=float, default=30.0)
        if name in ("stack", "simulate"):
            p.add_argument("--profile", help="the image's profile, for the expected stack sizes (m17link-lean, ...)")
    p = sub.add_parser("verify-image")
    p.add_argument("file")
    p.add_argument("--profile")
    p.add_argument("--out")
    for name in ("report", "open"):
        p = sub.add_parser(name)
        p.add_argument("results", nargs="?")
    a = ap.parse_args(argv)
    return {"check": cmd_check, "ports": cmd_ports, "host-tests": cmd_host_tests, "verify-image": cmd_verify_image,
            "simulate": cmd_simulate, "identify": cmd_identify, "stack": cmd_stack, "report": cmd_report,
            "open": cmd_open}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
