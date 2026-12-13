# SPDX-License-Identifier: MIT
"""Regenerate tests/fixtures/firmware_status_v2.json: the GET_INFO / GET_STATUS bytes the firmware's own TNC code
serializes (firmware_status_vectors.c compiled against a firmware tree).

  python3 tools/crosscheck/firmware_status_vectors.py --ref origin/claude/gracious-curie-y7kgt7
  python3 tools/crosscheck/firmware_status_vectors.py --tree /path/to/checkout

--ref reads the four source files with `git show` (nothing is checked out or merged). Needs a C compiler.
"""
import argparse
import datetime
import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
FILES = {"m17_tnc.c": "firmware/host_interface/m17_tnc.c", "m17_tnc.h": "firmware/host_interface/m17_tnc.h",
         "kiss.c": "host/kiss/src/kiss.c", "inc/m17link/kiss.h": "host/kiss/include/m17link/kiss.h"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--ref", help="git ref holding the firmware sources")
    g.add_argument("--tree", help="checkout holding the firmware sources")
    ap.add_argument("--out", default=str(ROOT / "tests/fixtures/firmware_status_v2.json"))
    a = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        (d / "inc/m17link").mkdir(parents=True)
        commit = ""
        for dst, src in FILES.items():
            if a.ref:
                data = subprocess.run(["git", "show", f"{a.ref}:{src}"], cwd=ROOT, check=True,
                                      capture_output=True).stdout
            else:
                data = (pathlib.Path(a.tree) / src).read_bytes()
            (d / dst).write_bytes(data)
        if a.ref:
            commit = subprocess.run(["git", "rev-parse", "--short", a.ref], cwd=ROOT, check=True, capture_output=True,
                                    text=True).stdout.strip()
        exe = d / "vectors"
        subprocess.run(["cc", "-std=c11", "-O1", "-Wall", "-I", str(d), "-I", str(d / "inc"),
                        str(ROOT / "tools/crosscheck/firmware_status_vectors.c"), str(d / "m17_tnc.c"),
                        str(d / "kiss.c"), "-o", str(exe)], check=True)
        out = subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout
    vectors = [json.loads(line) for line in out.splitlines() if line.strip()]
    doc = {"source": {"ref": a.ref or a.tree, "commit": commit,
                      "files": list(FILES.values()), "driver": "tools/crosscheck/firmware_status_vectors.c",
                      "generated": datetime.datetime.now(datetime.timezone.utc).date().isoformat(),
                      "note": "bytes serialized by the firmware's TNC code with a faked radio side (SIMULATION); not "
                              "read from a DM32"},
           "vectors": vectors}
    pathlib.Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(a.out).write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print(f"{len(vectors)} vectors -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
