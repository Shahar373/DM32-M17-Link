#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""fw_identify: which firmware is installed on the radio? Read only (Windows 11, Python 3.12).

    py tools\\diagnostics\\fw_identify.py identify --port COM4 --client C:\\dm32\\...\\rfoundry_debug.py
                                          [--kiss] [--out results\\installed]
    py tools\\diagnostics\\fw_identify.py match <sha256>         (look a hash up, no radio)
    py tools\\diagnostics\\fw_identify.py plan                   (print the requests, send nothing)

It runs RadioFoundry's debug client with an ALLOWLIST of three read-only requests: version, support (the build source
and the SHA-256 of the installed application image, hashed by the radio itself, docs/spec/debuglink.md 3.29) and
view --section m17link. With --kiss it then asks the M17 KISS TNC on the same port for GET_INFO and GET_STATUS
(tools/diagnostics/tnc_status.py: no arm request, no data frame). It never keys the transmitter, never flashes, never
writes a setting, never resets the radio.

The image hash is looked up in known_images.json (next to this script): each entry names the commit and profile it
was built from. A hash that is not there is reported as UNKNOWN: do not guess what it is, and do not flash over it
before the operator has a backup (docs/hardware/RECOVERY.md).

Output folder: one file per request, identify.json (requests, exit codes, SHA-256 of every file, the match) and
identify.md (a short readable summary).
Exit status: 0 identified (a known image); 1 a request failed or the image is unknown; 2 bad input.
"""
import argparse
import datetime as dt
import hashlib
import json
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from port_lock import PortHeld, client_keeps_the_lock, hold  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
KNOWN = HERE / "known_images.json"
PORT_RE = re.compile(r"^(COM[1-9][0-9]{0,2}|/dev/tty[A-Za-z0-9._-]{1,32})$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
KV_RE = re.compile(r"^\s*([A-Za-z_][\w.\-]*)\s*=\s*(.*?)\s*$")
REQUESTS = [("version.txt", ["version"]), ("support.txt", ["support"]),
            ("m17link.txt", ["view", "--section", "m17link"])]


def allowed(cmd: list) -> bool:
    """The only debug client requests this tool may send"""
    return cmd in ([c for _, c in REQUESTS])


def kv(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        m = KV_RE.match(line)
        if m:
            out.setdefault(m.group(1), m.group(2))
    return out


def load_known(path: pathlib.Path = KNOWN) -> list:
    doc = json.loads(path.read_text(encoding="utf-8"))
    return [e for e in doc["images"] if SHA_RE.match(e.get("sha256", ""))]


def match(sha: str, known: list) -> list:
    sha = (sha or "").lower()
    return [e for e in known if e["sha256"] == sha]


def describe(e: dict) -> str:
    return f"{e['profile']} at {e['commit']} ({e['role']})"


def run_client(client: pathlib.Path, port: str, cmd: list, timeout: float):
    if not allowed(cmd):
        raise SystemExit(f"refused request {cmd}")
    argv = [sys.executable, str(client), "--port", port, *cmd]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, **client_keeps_the_lock())
        return p.stdout + (("\n# stderr\n" + p.stderr) if p.stderr.strip() else ""), p.returncode
    except subprocess.TimeoutExpired:
        return f"# timed out after {timeout} s\n", -1


def run_kiss(port: str, timeout: float):
    argv = [sys.executable, str(HERE / "tnc_status.py"), "--serial", port]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return p.stdout + (("\n# stderr\n" + p.stderr) if p.stderr.strip() else ""), p.returncode
    except subprocess.TimeoutExpired:
        return f"# timed out after {timeout} s\n", -1


def validate(a) -> list:
    errs = []
    if not PORT_RE.match(a.port or ""):
        errs.append(f"--port {a.port!r}: expected COMn (or /dev/tty...)")
    client = pathlib.Path(a.client)
    if client.name != "rfoundry_debug.py" or not client.is_file():
        errs.append(f"--client {a.client!r}: the path of RadioFoundry's tools/rfoundry_debug.py")
    return errs


def identify(a) -> int:
    errs = validate(a)
    if errs:
        for e in errs:
            print("bad input:", e, file=sys.stderr)
        return 2
    known = load_known(pathlib.Path(a.known))
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    out = pathlib.Path(a.out) if a.out else pathlib.Path("results") / f"installed_{stamp}"
    out.mkdir(parents=True, exist_ok=False)
    rec = {"tool": "fw_identify", "port": a.port, "started": dt.datetime.now().isoformat(timespec="seconds"),
           "python": sys.version.split()[0], "requests": []}
    failed = 0
    texts = {}
    try:
        with hold(a.port, "fw_identify"):
            for name, cmd in REQUESTS:
                print(f"[identify] {' '.join(cmd)} -> {name}", flush=True)
                text, code = run_client(pathlib.Path(a.client), a.port, cmd, a.timeout)
                (out / name).write_text(text, encoding="utf-8")
                texts[name] = text
                failed += code != 0
                rec["requests"].append({"file": name, "request": cmd, "exit": code,
                                        "sha256": hashlib.sha256(text.encode()).hexdigest()})
    except PortHeld as e:
        print(f"not read: {e}", file=sys.stderr)
        out.rmdir()
        return 2
    if a.kiss:
        print("[identify] KISS GET_INFO, GET_STATUS -> tnc.txt", flush=True)
        text, code = run_kiss(a.port, a.timeout)
        (out / "tnc.txt").write_text(text, encoding="utf-8")
        texts["tnc.txt"] = text
        failed += code != 0
        rec["requests"].append({"file": "tnc.txt", "request": ["KISS", "GET_INFO", "GET_STATUS"], "exit": code,
                                "sha256": hashlib.sha256(text.encode()).hexdigest()})
    sup = kv(texts["support.txt"])
    ver = kv(texts["version.txt"])
    sha = sup.get("image.sha256", "").lower()
    hits = match(sha, known) if SHA_RE.match(sha) else []
    rec.update({"image_sha256": sha or None, "image_size": sup.get("image.size"), "version": ver,
                "matches": hits, "failed_requests": failed,
                "finished": dt.datetime.now().isoformat(timespec="seconds")})
    if hits:
        verdict = "IDENTIFIED: " + "; ".join(describe(e) for e in hits)
    elif SHA_RE.match(sha):
        verdict = "UNKNOWN: the radio's image hash is not in known_images.json. Do not flash over it without a backup."
    else:
        verdict = "NO HASH: the radio did not report an image hash (an older build, or the request failed)."
    rec["verdict"] = verdict
    (out / "identify.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    md = ["# Installed firmware", "", f"- {verdict}", f"- image.sha256: `{sha or 'unavailable'}`",
          f"- image.size: {sup.get('image.size', 'unavailable')}",
          f"- version: {', '.join(f'{k}={v}' for k, v in ver.items()) or 'unavailable'}",
          f"- requests failed: {failed}", f"- read: {rec['started']} on {a.port}", "",
          "Read-only requests only: version, support, view --section m17link"
          + (", KISS GET_INFO/GET_STATUS." if a.kiss else ".")]
    (out / "identify.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(verdict)
    print(f"files: {out}")
    return 0 if hits and not failed else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("identify")
    c.add_argument("--port", required=True)
    c.add_argument("--client", required=True, help="RadioFoundry's tools/rfoundry_debug.py")
    c.add_argument("--kiss", action="store_true", help="also read the KISS TNC's GET_INFO and GET_STATUS")
    c.add_argument("--timeout", type=float, default=120.0, help="seconds per request (the hash takes ~20 steps)")
    c.add_argument("--known", default=str(KNOWN))
    c.add_argument("--out")
    m = sub.add_parser("match")
    m.add_argument("sha256")
    m.add_argument("--known", default=str(KNOWN))
    sub.add_parser("plan", help="print the requests identify would send, and send nothing")
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        for name, cmd in REQUESTS:
            print(f"{name:14} {' '.join(cmd)}")
        print(f"{'tnc.txt':14} KISS GET_INFO, GET_STATUS (with --kiss)")
        return 0
    if a.cmd == "match":
        sha = a.sha256.lower()
        if not SHA_RE.match(sha):
            print("bad input: 64 hex digits", file=sys.stderr)
            return 2
        hits = match(sha, load_known(pathlib.Path(a.known)))
        print("\n".join(describe(e) for e in hits) if hits else "UNKNOWN")
        return 0 if hits else 1
    return identify(a)


if __name__ == "__main__":
    sys.exit(main())
