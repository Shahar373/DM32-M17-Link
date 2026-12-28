# SPDX-License-Identifier: MIT
"""python -m lrdlab demo | serve | analyse | sdr | check      (python -m lrdlab COMMAND --help)"""
import argparse
import sys
from pathlib import Path

from . import HOME, NUMPY_DECODER


def main(argv=None):
    a = argparse.ArgumentParser(prog="python -m lrdlab", description="LRD signal lab, phase 2: offline analysis of recordings. Never opens a radio, an SDR or an outside connection.")
    s = a.add_subparsers(dest="cmd", required=True)
    p = s.add_parser("serve", help="the laboratory in the browser, on this computer only")
    p.add_argument("--folder", default=HOME / "captures", help="where the recordings are (default: phase2/captures)")
    p.add_argument("--reports", default=HOME / "reports")
    p.add_argument("--port", type=int, default=8732)
    p.add_argument("--no-browser", action="store_true")
    p = s.add_parser("demo", help="make synthetic recordings and a report from them")
    p.add_argument("--out", default=HOME / "captures" / "demo")
    p.add_argument("--report", default=HOME / "reports" / "demo.html")
    p = s.add_parser("analyse", help="captures -> report")
    p.add_argument("captures", nargs="+", help="folders with capture.json and capture.raw")
    p.add_argument("-o", "--out", default="lrd-report.html")
    p.add_argument("--sdr", help="IQ recording of the same time (WAV, RF64, SigMF, raw with sidecar); one capture only")
    p.add_argument("--offset", type=float, help="Hz from the SDR's center to the DM32's channel; computed when both files say their frequency")
    p.add_argument("--center", type=float, help="the SDR's center frequency in Hz, when the file does not say it")
    p.add_argument("--iq-order", choices=("IQ", "QI"))
    p.add_argument("--one-antenna", action="store_true", help="both receivers were on one antenna through a splitter")
    p.add_argument("--json", help="write the numbers here too")
    p.add_argument("--wave-seconds", type=float, default=60., help="how much of the samples the report carries (default 60)")
    p = s.add_parser("sdr", help="look at an IQ recording alone: format, level, clipping, is the carrier steady?")
    p.add_argument("file")
    p.add_argument("--offset", type=float, default=0.)
    p.add_argument("--center", type=float)
    p.add_argument("--iq-order", choices=("IQ", "QI"))
    p.add_argument("--start", type=float, default=0.)
    p.add_argument("--seconds", type=float, default=120.)
    p = s.add_parser("check", help="only check capture files against LRD-CAPTURE-V1")
    p.add_argument("captures", nargs="+")
    v = a.parse_args(argv)
    for f in (sys.stdout, sys.stderr):
        if hasattr(f, "reconfigure"):
            f.reconfigure(encoding="utf-8", errors="replace")                              # Windows consoles
    if v.cmd == "check":
        from . import capture
        bad = 0
        for c in v.captures:
            r = capture.read(c)
            bad += not r.ok
            print(f"{c}: {'OK' if r.ok else 'REJECTED'} ({r.label})")
            for i in r.issues:
                print(f"  {i.level:8}{i.code:20}{i.text}")
        return int(bad > 0)
    if v.cmd == "sdr":
        from . import analyse, iq
        q = iq.load(v.file, v.start, v.seconds, v.iq_order, v.center)
        r = analyse.sdr(q, v.offset)
        print(f"{v.file}\n  {q.kind}, {q.rate:g} samples/s, {r['file_seconds']:.1f} s in the file, center {q.center if q.center is not None else 'unknown'} Hz\n  level {r['stats']['rms_dbfs']:.1f} dBFS, peak {r['stats']['peak_dbfs']:.1f} dBFS (of the file's scale; NOT dBm)" if "stats" in r else v.file)
        for i in r["issues"]:
            print(f"  {i['level']:8}{i['code']:16}{i['text']}")
        c = r.get("carrier")
        print("  carrier:", "none steady enough" if not c or not c["found"] else f"{c['offset_hz']:+.1f} Hz from there, {c['cn0_dbhz']:.0f} dB-Hz, drift {c['drift_hz_s']:+.2f} Hz/s, growth shortfall {c['deficit_db']:.2f} dB ({'steady enough as a test signal' if c['deficit_db'] < .8 else 'too unsteady to test a DM32 with'})")
        return int(not r["valid"])
    from . import server, session
    if NUMPY_DECODER:
        print("(no C compiler found: the decoder runs in numpy, with the same results)")
    if v.cmd == "serve":
        server.serve(v.folder, v.reports, v.port, not v.no_browser)
        return 0
    if v.cmd == "demo":
        from . import synth
        d = synth.make(v.out)
        rs = [session.analyse(d / n, d / f"{n}-sdr.wav" if "pair" in n else None) for n in synth.SCENES]
        print(f"SYNTHETIC recordings: {d}\nReport: {session.report(rs, v.report, wave_s=20.)}")
        for r in rs:
            j = session.D.judge([r])
            print(f"  {r['id']:20} " + ", ".join(f"{k} {j[k]['cls']}" for k in ("integrity", "phase", "afc", "lrdm30")))
        return 0
    if v.sdr and len(v.captures) != 1:
        a.error("--sdr goes with exactly one capture")
    rs = [session.analyse(c, v.sdr, v.offset, v.one_antenna, center=v.center, order=v.iq_order) for c in v.captures]
    print(session.summary(rs))
    print(f"\nReport: {session.report(rs, v.out, wave_s=v.wave_seconds)}")
    if v.json:
        import json
        d = session.build(rs)
        for r in d["captures"]:
            for k in ("wave", "waterfall"):
                r.pop(k, None)
        Path(v.json).write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
    return int(not any(r.get("valid") for r in rs))


if __name__ == "__main__":
    sys.exit(main())
