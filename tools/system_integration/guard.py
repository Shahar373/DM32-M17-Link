#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Junit guard for tests/system_integration. Stricter than ci_guard: the set of non-passing tests must be EXACTLY the known
expected failures, as xfail (not a plain skip), and the total must match. So an unrelated skipped, renamed or missing test cannot
silently take the place of the expected G-3 failure, and a G-3 fix (strict xfail -> XPASS = failure) turns the run red on purpose.
   usage: guard.py junit.xml --total N (--xfail NAME [--xfail ...] | --xfail-file tests/system_integration/EXPECTED_XFAIL.txt)
The expected-failure list lives in EXPECTED_XFAIL.txt (one test name per line, '#' comments, an empty list is valid: "no known
defect"). Procedure when a defect is genuinely fixed: the strict xfail turns into XPASS (= red, on purpose); verify the fix against
the component, delete the xfail marker in the test, delete the line from EXPECTED_XFAIL.txt, lower nothing else: the total stays."""
import argparse
import sys
import xml.etree.ElementTree as ET


def check(path, total, xfails):
    cases = [c for c in ET.parse(path).getroot().iter("testcase")]
    bad, skipped, passed = [], {}, 0
    for c in cases:
        name = c.get("name")
        if c.find("failure") is not None or c.find("error") is not None:
            bad.append(f"FAILED {name}")
        elif (s := c.find("skipped")) is not None:
            skipped[name] = s.get("type", "")
        else:
            passed += 1
    if len(cases) != total:
        bad.append(f"expected exactly {total} tests, junit has {len(cases)}")
    want = set(xfails)
    if set(skipped) != want:
        bad.append(f"non-passing tests {sorted(skipped)} != expected xfails {sorted(want)}")
    for n, t in skipped.items():
        if n in want and "xfail" not in t:
            bad.append(f"{n} is expected as xfail but was reported as '{t}' (a plain skip)")
    if passed != total - len(want):
        bad.append(f"{passed} passed, expected {total - len(want)}")
    return bad, passed, skipped


def read_xfail_file(path):
    out = []
    for line in open(path, encoding="utf-8"):
        line = line.split("#", 1)[0].strip()
        if line:
            out.append(line)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("junit")
    ap.add_argument("--total", type=int, required=True)
    ap.add_argument("--xfail", action="append", default=[])
    ap.add_argument("--xfail-file", help="file with one expected-xfail test name per line")
    a = ap.parse_args()
    xf = list(a.xfail) + (read_xfail_file(a.xfail_file) if a.xfail_file else [])
    bad, passed, skipped = check(a.junit, a.total, xf)
    print(f"system-integration guard: {passed} passed, xfail/skipped={sorted(skipped)}")
    for b in bad:
        print("GUARD FAILED:", b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
