#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""CI: the offline preflight of a Lean-based image (m17link-preview) against m17link-lean's.

tools/preflight/m17link_preflight.py requires the full profiles' feature list (the Phase 4 brief), and the Lean
profiles leave the network services out by design (firmware/profiles.md). This check does not relax that list: the
Preview's report must pass every firmware and profile check (board, TX guard proofs, real TX entry, host link, no
RAM-stub entry, pinned revision ...) and its one allowed FAIL is "required features missing" with exactly the features
Lean's own report misses, and only network ones. Anything else fails.

    python tools/phase27a/check_preview_preflight.py pf-m17link-lean.json pf-m17link-preview.json
"""
import json
import sys

MISSING = "required features missing: "
# What Lean leaves out (profiles.md, Lean): the network services, nothing else
NETWORK = {"DMR_IP_GATEWAY", "NET_PPP", "NET_HTTP", "NET_WEBCTL", "SNMP", "TFTP", "MDNS"}


def missing(report):
    """the features the report says are missing, and the firmware/profile items that did not pass otherwise"""
    feats, bad = None, []
    for i in report["items"]:
        if i["area"] not in ("firmware", "profile") or i["status"] in ("PASS", "INFO"):
            continue
        if i["status"] == "FAIL" and i["check"].startswith(MISSING) and feats is None:
            feats = {f.strip() for f in i["check"][len(MISSING):].split(",")}
        else:
            bad.append(f"{i['status']}: {i['area']}: {i['check']}")
    return feats or set(), bad


def main(lean_path, preview_path):
    lean, lean_bad = missing(json.load(open(lean_path, encoding="utf-8")))
    prev, prev_bad = missing(json.load(open(preview_path, encoding="utf-8")))
    errors = [f"lean: {b}" for b in lean_bad] + [f"preview: {b}" for b in prev_bad]
    if prev != lean:
        errors.append(f"preview misses {sorted(prev)}, lean misses {sorted(lean)}: not the same")
    if not prev <= NETWORK:
        errors.append(f"preview misses non-network features: {sorted(prev - NETWORK)}")
    for e in errors:
        print("FAIL:", e)
    if not errors:
        print(f"preview preflight: every firmware/profile check passes; misses only Lean's network features "
              f"({', '.join(sorted(prev))})")
    return 1 if errors else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1], sys.argv[2]))
