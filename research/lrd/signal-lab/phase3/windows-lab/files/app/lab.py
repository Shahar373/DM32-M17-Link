# SPDX-License-Identifier: MIT
"""What the launchers call: python app/lab.py serve | demo | check | file PATH | (any command of lrdlab: analyse, sdr, ...)
Folders: recordings/ and reports/ beside the launchers. Nothing here opens a device or an outside connection."""
import hashlib
import json
import platform
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
for f in (sys.stdout, sys.stderr):
    if hasattr(f, "reconfigure"):
        f.reconfigure(encoding="utf-8", errors="replace")

IQ = (".wav", ".iq", ".cs16", ".cf32", ".cs8", ".cu8", ".raw", ".sigmf-meta", ".sigmf-data")


def lab():
    """lrdlab, always with the decoder in numpy: this package carries no C"""
    from lrdlab import nocc
    nocc.install(True)
    from lrdlab.__main__ import main
    return main


def verdicts(folder):
    """Four known synthetic recordings, one of them a pair of radio and SDR with a burst to decode, analysed here -> {recording: {question: class}}"""
    lab()
    from lrdlab import session, synth
    names = ["04-carrier-short", "05-carrier-stops", "10-damaged", "11-pair"]
    d = synth.make(folder, names)
    return {n: {k: v["cls"] for k, v in session.D.judge([session.analyse(d / n, d / f"{n}-sdr.wav" if "pair" in n else None)]).items()} for n in names}


def check():
    bad = []

    def say(ok, what):
        print(("  ok      " if ok else "  FAILED  ") + what)
        bad.extend([] if ok else [what])
    m = json.loads((ROOT / "app" / "manifest.json").read_text("utf-8"))
    print(f"LRD-LAB {m['version']}")
    say(sys.version_info >= (3, 11) and sys.maxsize > 2 ** 32, f"Python {platform.python_version()}, {platform.system()} {platform.release()}")
    try:
        import numpy
        import scipy
        say(True, f"numpy {numpy.__version__}, scipy {scipy.__version__}")
    except ImportError as e:
        say(False, f"numpy and scipy: {e}")
        return 1
    wrong = [n for n, h in m["files"].items() if not (ROOT / n).is_file() or hashlib.sha256((ROOT / n).read_bytes()).hexdigest() != h]
    say(not wrong, f"{len(m['files'])} files as they left the project" if not wrong else "changed or missing: " + ", ".join(wrong[:5]))
    with tempfile.TemporaryDirectory() as t:
        try:
            v = verdicts(t)
            differ = [f"{n}/{k}: {v[n].get(k)} instead of {c}" for n, q in m["expected"].items() for k, c in q.items() if v[n].get(k) != c]
            say(not differ, "four known synthetic recordings give the known results" if not differ else "; ".join(differ[:5]))
        except Exception as e:                         # whatever it is, the person must read it
            say(False, f"the known recordings: {type(e).__name__}: {e}")
    print("Ready." if not bad else "Not ready: see FAILED above.")
    return int(bool(bad))


def one(path):
    main = lab()
    p = Path(path)
    if p.name.lower() in ("capture.json", "capture.raw"):
        p = p.parent
    if p.is_dir() and (p / "capture.json").exists():
        return main(["check", str(p)])
    if p.is_file() and p.suffix.lower() in IQ:
        r = main(["sdr", str(p)])
        print("  The carrier line above is about the recording's center. For a channel beside it: START_LAB.bat sdr \"FILE\" --offset HZ")
        return r
    print(f"{p}: " + ("not found" if not p.exists() else "neither a DM32 capture (a folder with capture.json and capture.raw) nor an IQ recording (" + ", ".join(IQ) + ")"))
    return 1


def run(a):
    cmd, rest = (a[0].lower(), a[1:]) if a else ("serve", [])
    if cmd == "check" and not rest:
        return check()
    if cmd == "file":
        return one(rest[0]) if rest else 2
    main = lab()
    if cmd == "serve":
        (ROOT / "recordings").mkdir(exist_ok=True)
        return main(["serve", "--folder", str(ROOT / "recordings"), "--reports", str(ROOT / "reports"), *rest])
    if cmd == "demo":
        r = main(["demo", "--out", str(ROOT / "recordings" / "demo"), "--report", str(ROOT / "reports" / "demo.html"), *rest])
        if r == 0 and sys.platform == "win32":
            import os
            os.startfile(ROOT / "reports" / "demo.html")
        return r
    return main([cmd, *rest])


if __name__ == "__main__":
    try:
        sys.exit(run(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(0)
