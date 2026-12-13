#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 9 kit check: offline validation on the operator's PC (Windows 11, Python 3.12 x64). No radio, no port.

    py -3.12 windows\\kit_check.py [--json results\\kit_check.json]

Checks: the Python version and architecture; the packages the kit needs (pyserial for the radio, PySide6 and numpy
for Studio); every file against SHA256SUMS.txt; MANIFEST.json is present and names the commits; the SDK's KISS client
against the simulated TNC (GET_INFO, GET_STATUS, quick replies read and written on the simulated radio); and the
read-only tools' request plans. Exit status: 0 PASS, 1 FAIL.
"""
import argparse
import hashlib
import importlib
import json
import pathlib
import platform
import subprocess
import sys

KIT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(KIT / "sdk" / "python"), str(KIT / "studio")]


def check(results, name, fn):
    try:
        detail = fn()
        results.append({"check": name, "result": "PASS", "detail": detail or ""})
    except Exception as e:      # every failure is a line in the report, never a crash
        results.append({"check": name, "result": "FAIL", "detail": f"{type(e).__name__}: {e}"})


def python_version(any_python=False):
    v = sys.version_info
    bits = platform.architecture()[0]
    if (v.major, v.minor) != (3, 12) and not any_python:
        raise RuntimeError(f"Python {v.major}.{v.minor}; the kit is validated on 3.12 (py -3.12)")
    if bits != "64bit":
        raise RuntimeError(f"{bits} Python; install the 64-bit (x64) Python 3.12")
    if (v.major, v.minor) != (3, 12):
        return f"Python {platform.python_version()} {bits}: version check skipped (--any-python)"
    return f"Python {platform.python_version()} {bits} on {platform.system()} {platform.release()}"


def package(name, what):
    def fn():
        m = importlib.import_module(name)
        return f"{name} {getattr(m, '__version__', getattr(m, 'VERSION', '?'))} ({what})"
    return fn


def sums():
    f = KIT / "SHA256SUMS.txt"
    bad, n = [], 0
    for line in f.read_text(encoding="utf-8").splitlines():
        want, rel = line.split(None, 1)
        p = KIT / rel.strip().lstrip("*")
        n += 1
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != want:
            bad.append(rel)
    if bad:
        raise RuntimeError(f"{len(bad)} of {n} files differ or are missing: {', '.join(bad[:5])}")
    return f"{n} files match"


def manifest():
    m = json.loads((KIT / "MANIFEST.json").read_text(encoding="utf-8"))
    for k in ("repo_commit", "radiofoundry_base", "overlays", "firmware_images_included"):
        if k not in m:
            raise RuntimeError(f"MANIFEST.json has no {k}")
    if m["firmware_images_included"]:
        raise RuntimeError("this kit must not carry firmware images")
    return f"commit {m['repo_commit']}, RadioFoundry {m['radiofoundry_base']}, {len(m['overlays'])} overlays"


def sdk_sim():
    from m17link import kiss as K
    from m17link import peer_sim as S
    from m17link import quick_replies as Q
    from m17link.client import KissClient
    _, radio, _ = S.pair("N0SIM", "N0PEER", quick_replies=True)
    cl = KissClient(S.PeerTransport(radio), reconnect_attempts=1, reconnect_backoff=0.01).start()
    try:
        caps = cl.get_info().capabilities
        if not caps & K.CAP_SIMULATION:
            raise RuntimeError("the simulated radio did not say SIMULATION")
        if not caps & K.CAP_QUICK_REPLIES:
            raise RuntimeError("the simulated radio does not offer quick replies")
        before = cl.quick_replies_get().document["replies"]
        doc = Q.build(["QSL", "בדרך"], ids=[4, 9])
        res = cl.quick_replies_set(doc)
    finally:
        cl.close()
    if not Q.same_list(doc, res["readback"]):
        raise RuntimeError("quick replies did not read back unchanged")
    return f"GET_INFO (SIMULATION); quick replies: {len(before)} read, 2 written and read back unchanged"


def studio():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if sys.platform == "win32" and not list((KIT / "sdk" / "python" / "m17link").glob("*m17link.dll")):
        raise RuntimeError("sdk\\python\\m17link has no libm17link.dll: the kit was made without the Windows build")
    import m17link_studio
    from m17link_studio import app  # noqa: F401  the main window's module and everything it imports
    return f"m17link_studio {m17link_studio.__version__} imports"


def plans():
    out = []
    for tool, args in (("fw_identify.py", ["plan"]), ("hw_collect.py", ["plan", "--reps", "1"])):
        p = subprocess.run([sys.executable, str(KIT / "tools" / "diagnostics" / tool), *args], capture_output=True,
                           text=True, timeout=60)
        if p.returncode != 0:
            raise RuntimeError(f"{tool} plan: {p.stderr.strip()}")
        out.append(f"{tool}: {len(p.stdout.splitlines())} read-only requests")
    return "; ".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json")
    ap.add_argument("--any-python", action="store_true", help=argparse.SUPPRESS)    # the kit's own test on Linux
    a = ap.parse_args(argv)
    r = []
    check(r, "Python 3.12 x64", lambda: python_version(a.any_python))
    check(r, "pyserial", package("serial", "the radio's COM port"))
    check(r, "PySide6", package("PySide6", "Studio"))
    check(r, "numpy", package("numpy", "Studio signal views"))
    check(r, "SHA256SUMS.txt", sums)
    check(r, "MANIFEST.json", manifest)
    check(r, "SDK against the simulated TNC", sdk_sim)
    check(r, "Studio", studio)
    check(r, "read-only request plans", plans)
    for x in r:
        print(f"{x['result']:4}  {x['check']}: {x['detail']}")
    ok = all(x["result"] == "PASS" for x in r)
    print("RESULT:", "PASS" if ok else "FAIL")
    if a.json:
        pathlib.Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(a.json).write_text(json.dumps({"result": "PASS" if ok else "FAIL", "checks": r}, indent=2),
                                        encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
