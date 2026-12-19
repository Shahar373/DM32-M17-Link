#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Junit guard for tests/system_integration. Stricter than ci_guard: the set of non-passing tests must be EXACTLY the known
expected failures, as xfail (not a plain skip), and the total must match. So an unrelated skipped, renamed or missing test cannot
silently take the place of the expected G-3 failure, and a G-3 fix (strict xfail -> XPASS = failure) turns the run red on purpose.
   usage: guard.py junit.xml --total 36 --xfail test_lost_frames_are_visible_in_the_gateway_voice_record [--xfail ...]"""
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("junit")
    ap.add_argument("--total", type=int, required=True)
    ap.add_argument("--xfail", action="append", default=[])
    a = ap.parse_args()
    bad, passed, skipped = check(a.junit, a.total, a.xfail)
    print(f"system-integration guard: {passed} passed, xfail/skipped={sorted(skipped)}")
    for b in bad:
        print("GUARD FAILED:", b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
