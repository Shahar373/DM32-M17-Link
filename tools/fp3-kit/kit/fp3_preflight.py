#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""M17Link's preflight for an FP3 image: every check of m17link_preflight.py, and the proof that the image is the firmware kind this
kit is meant to hold (fp3_profiles.json, 'intended').

No failed check is turned into a pass. For a receive-only image the tool's own mode for a locked transmitter is used (--rf-locked, from
fp3 commit f87f9d1). An older tool has only the map check for images that can transmit, the wrong question here; it is replaced: the transmitter entry must be the 4-byte stub and nothing that
starts, feeds or drives it may be linked. An image of the other kind fails here, whichever way round.
"""
import importlib.util
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def base():
    p = os.path.join(HERE, "m17link", "tools", "preflight", "m17link_preflight.py")
    spec = importlib.util.spec_from_file_location("m17link_preflight", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def linked(mp, pattern):
    return sorted(set(re.findall(r"^ \.(?:text|ramfunc|hot|cold)[\w.]*?\.(%s)(?:\.(?:constprop|isra|part|cold)[\w.]*)?(?=\s)" % pattern, mp, re.M)))


def check_kind(rep, fw, want, kind, fixture, pf):
    """the intended profile, item by item"""
    def say(ok, text):
        rep.add("profile", "PASS" if ok else "FAIL", f"{kind}: {text}")
    flags = pf.parse_flags(open(os.path.join(fw, "flags"), encoding="utf-8", errors="replace").read())
    wrong = [f"{k}={flags.get(k, 'not set')}" for k, v in want["flags"].items() if (flags.get(k, "0") != "0" if v is None else flags.get(k) != v)]
    say(not wrong, f"{len(want['flags'])} build switches are the intended ones" + (": wrong " + ", ".join(wrong) if wrong else ""))
    mp = pf.live_map(open(os.path.join(fw, "rfoundry_dm32.map"), encoding="utf-8", errors="replace").read())
    t = re.search(r"^ \.text\.tx\s+0x[0-9a-f]+\s+0x([0-9a-f]+)\s+\S*radio_dm32\.o", mp, re.M)
    size = int(t.group(1), 16) if t else None
    if want["tx_entry"] == "stub":
        say(size == 4, "the board's transmit entry is the 4-byte stub" + ("" if size == 4 else f": it is {size} bytes, THIS IMAGE MAY TRANSMIT" if size else ": not found"))
    else:
        say(size is not None and size > 4, "the board's transmit entry is the real one" + ("" if size and size > 4 else ": it is the locked stub" if size else ": not found"))
    for what, names in want["linked"].items():
        miss = [n for n in names if not linked(mp, n)]
        say(not miss, f"{what} is linked" + (": missing " + ", ".join(miss) if miss else ""))
    there = [x for n in want["not_linked"] for x in linked(mp, n)]
    say(not there, "nothing linked that this kind must not have" + (": found " + ", ".join(there) if there else ""))
    for x in want["by_test"]:               # said openly: this tool cannot prove it
        rep.add("profile", "INFO", f"{kind}: a map cannot show this, see the test results in candidate.json: {x}")
    for x in want["undefined"]:             # nobody has written it yet: it cannot be proven, and only a fixture may go on without it
        rep.add("profile", "INFO" if fixture else "FAIL", f"{kind}: NOT DEFINED YET, not checked: {x}", not fixture)


def main():
    pf = base()
    if "--calibration-page" in sys.argv:        # where the kit found this radio's one page. The tool still searches the whole area and wants exactly this one
        i = sys.argv.index("--calibration-page")
        pf.CAL_EXPECTED = int(sys.argv[i + 1], 16)
        del sys.argv[i:i + 2]
    with open(os.path.join(HERE, "fp3_profiles.json"), encoding="utf-8") as f:
        d = json.load(f)
    kind = d["intended"]
    want, original = d[kind], pf.check_image

    own_mode = hasattr(pf, "check_rf_locked_map")

    def check_image(rep, fw, *mode):        # the kind decides the mode, not the command line
        if not own_mode and not want["can_transmit"]:
            def locked_map(rep, mp, t):
                rep.add("profile", "PASS" if re.search(r"^ \.text\.hostlink_", mp, re.M) else "FAIL", "host link (KISS TNC) code is linked")
                rep.add("profile", "FAIL" if "core/stubentry/" in mp else "PASS", "no RAM-stub entry from the debug link (CONFIG_STUB_ENTRY off)")
            pf.check_rxtx_map = locked_map
        original(rep, fw, *((want["can_transmit"], not want["can_transmit"]) if own_mode else (True,)))
        if os.path.isfile(os.path.join(fw, "flags")) and os.path.isfile(os.path.join(fw, "rfoundry_dm32.map")):
            check_kind(rep, fw, want, kind, d["kit"] == "FIXTURE", pf)
    pf.check_image = check_image
    return pf.main()


if __name__ == "__main__":
    sys.exit(main())
