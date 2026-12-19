# SPDX-License-Identifier: MIT
"""python -m m17link_dv [--out DIR] [--quick] [--fixtures]   (offline; never transmits)"""
import argparse
import json
import sys

from . import audio, harness


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="m17link_dv", description=__doc__)
    ap.add_argument("--out", default="dv_report")
    ap.add_argument("--quick", action="store_true", help="shorter clips (about a minute)")
    ap.add_argument("--fixtures", action="store_true", help="also write the reference WAV/OGG recordings")
    a = ap.parse_args(argv)
    if not audio.ffmpeg():
        print("ffmpeg not found: install it (sudo apt install ffmpeg)", file=sys.stderr)
    if a.fixtures:
        harness.make_fixtures(a.out + "/fixtures")
    rep = harness.run_all(a.out, quick=a.quick)
    bad = {k: v.get("error") or v.get("blocked") for k, v in rep["paths"].items() if v.get("error") or v.get("blocked")}
    print(json.dumps({"report": a.out + "/report.json", "problems": bad}, indent=1))
    return 1 if any(v.get("error") for v in rep["paths"].values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
