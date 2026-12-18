#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Fail a CI job unless the datavoice suite really ran: a minimum number of executed tests, no failures, and no
skips beyond an explicit allowance. A missing dependency makes pytest skip rather than fail, which would let a job
go green without testing anything; this closes that gap.

  python datavoice/tools/ci_guard.py junit.xml --min-tests 90 --max-skipped 0
"""
import argparse
import sys
import xml.etree.ElementTree as ET


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("junit")
    ap.add_argument("--min-tests", type=int, required=True)
    ap.add_argument("--max-skipped", type=int, default=0)
    a = ap.parse_args(argv)
    root = ET.parse(a.junit).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    n = sum(int(s.get("tests", 0)) for s in suites)
    bad = sum(int(s.get("failures", 0)) + int(s.get("errors", 0)) for s in suites)
    skipped = sum(int(s.get("skipped", 0)) for s in suites)
    executed = n - skipped
    print(f"datavoice tests: {n} collected, {executed} executed, {skipped} skipped, {bad} failed/errors")
    for case in root.iter("testcase"):
        if case.find("skipped") is not None:
            print("  skipped:", case.get("classname"), case.get("name"), "-", (case.find("skipped").get("message") or "")[:100])
    problems = []
    if bad:
        problems.append("failures present")
    if executed < a.min_tests:
        problems.append(f"only {executed} tests executed, expected at least {a.min_tests}")
    if skipped > a.max_skipped:
        problems.append(f"{skipped} skipped, allowed {a.max_skipped}")
    if problems:
        print("GUARD FAILED:", "; ".join(problems))
        return 1
    print("guard ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
