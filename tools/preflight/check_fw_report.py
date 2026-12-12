#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""CI: fail unless every firmware and profile check in a preflight JSON report passed."""
import json
import sys

r = json.load(open(sys.argv[1], encoding="utf-8"))
bad = [i for i in r["items"] if i["area"] in ("firmware", "profile") and i["status"] not in ("PASS", "INFO")]
for i in bad:
    print(f"{i['status']}: {i['area']}: {i['check']}")
sys.exit(1 if bad else 0)
