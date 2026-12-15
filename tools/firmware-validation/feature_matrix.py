#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 16.1 feature preservation matrix (STATIC ANALYSIS of the built images, not a hardware test).

For each profile it reads the linked symbols of firmware/_work/pr/build/m17link-<profile>/rfoundry_dm32.elf (csky-elf-nm)
and checks, per feature, that the functions that implement it are linked (mandatory features) or absent (features a
lean profile leaves out). A linked function proves the code is in the image, not that it works on a radio: the
behavior evidence is the host tests and the simulator runs named in `evidence`.

  feature_matrix.py [--out docs/phase16-1/data/feature_matrix.json] [--profiles p1,p2,...]
Exit 1 if a mandatory feature is missing from a profile that must keep it, or an excluded one is linked.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
NM = ROOT / "firmware/_work/toolchain/opt/csky-elf/bin/csky-elf-nm"
BUILD = ROOT / "firmware/_work/pr/build"
LEAN = ("m17link-lean", "m17link-lean-net")
FULL = ("m17link-integration", "m17link-daily")
PROFILES = LEAN + FULL + ("m17link-experimental",)

# id: (title, symbols that must all be linked, evidence beyond the symbol check)
MANDATORY = {
    "m17_voice": ("M17 voice (Codec 2 3200/1600)", ["m17VoiceStreaming", "m17VoiceSetTx1600", "m17_rx_init"],
                  "tests/host m17 voice SIL tests (RadioFoundry host suite)"),
    "m17_messaging": ("M17 text messaging", ["m17l_msgr_init", "m17l_vd_encode", "m17l_vd_decode", "m17l_vd_get_text"],
                      "m17lInputTest; UI gallery 03, 04, 05, 07"),
    "delivery_status": ("Delivery status and failure reasons", ["m17l_msgr_tx_result_why", "m17l_vd_get_ack"],
                        "m17lReasonsHe; UI gallery 08, 09, 10, 11"),
    "history": ("Message history (inbox, sent, conversations)", ["m17l_msgr_inbox_at", "m17l_msgr_sent_at",
                                                                 "m17l_msgr_find"], "UI gallery 04, 05, 06"),
    "hebrew_ui": ("Hebrew UI, RTL text and input", ["lang_he_table", "m17h_glyph", "m17h_disp_has_rtl",
                                                    "m17h_in_backspace"], "UI gallery HE column; m17lInputTest"),
    "english_ui": ("English UI", ["lang_en_table"], "UI gallery EN column"),
    "location": ("Location (GPS and M17 position)", ["position_nmea", "m17l_vd_get_location", "m17l_vd_coord_text"],
                 "UI gallery 13, 14"),
    "analog_fm": ("Analog VHF/UHF FM", ["hrc7000_fm_rx", "fm_key_down", "fm_tx_end", "ctcss_by_addr", "dtmf_poll"],
                  "upstream host tests (fm, ctcss, dtmf)"),
    "broadcast_fm": ("Broadcast FM receive", ["bcast_cfg"], "upstream host tests"),
    "airband": ("Airband receive (AM; TX refused)", ["radio_am_tx_refused"], "upstream host tests"),
    "dmr_voice": ("DMR voice", ["dmr_call_init", "dmr_call_poll"], "upstream host tests"),
    "dmr_emergency": ("DMR emergency", ["dmr_emergency_start", "dmr_emergency_alert", "dmr_emergency_in_progress", "emergencyFinish"],
                      "upstream host tests (emergency)"),
    "crash_reporting": ("Crash capture and report", ["crash_commit", "crash_assert", "debuglink_cmd_crash"],
                        "upstream crash host tests"),
    "tx_guard": ("TX guard (host TX goes through the guard)", ["m17link_remote_tx_use", "m17link_tx_menu_hold"],
                 "build_profiles.sh link check; host tests"),
    "usb_diagnostics": ("Debug link diagnostics over USB", ["debuglink_view_m17_rx", "m17link_csma_view"],
                        "tools/rfoundry_debug.py; fwval.py simulate"),
    "stack_diagnostics": ("Task stack section m17_stack (Phase 16.1C)", ["m17link_stack_view"],
                          "m17lStackViewTest; tests/firmware_validation"),
    "battery": ("Battery monitoring and warning", ["batt_update", "batt_critical_for", "battery_pct"],
                "UI gallery 12"),
    "config_compat": ("Settings store (same layout, same defaults)", ["settings_defaults", "settings_begin"],
                      "upstream settings host tests; no settings key changed in Phase 16.1"),
}
# id: (title, symbol prefixes none of which may be linked in a lean profile)
LEAN_EXCLUDED = {
    "band_scope": ("Band scope", ["m17l_scope_"]),
    "dmr_data_advanced": ("Advanced DMR data (LRRP, ARS)", ["lrrp", "ars_"]),
    "combined_inbox": ("Combined inbox (M17 + DMR)", ["m17a_all_"]),
    "ip_services": ("Web control, rigctl, SNMP, TFTP, mDNS", ["ws_", "webctl_", "rigctld_", "snmp_", "tftp_", "mdns_"]),
    "roaming_tools": ("Roaming tools", ["roam_abort", "roam_cancel", "roam_detail"]),
}
# m17link-daily is the English-only daily image (profiles.md): Hebrew comes in with the integration UI switches
NOT_IN = {"hebrew_ui": {"m17link-daily": "not in this profile (English-only build, by design)"},
          "english_ui": {"m17link-daily": "English-only build: the text is compiled in, no language table"}}
LEAN_ONLY_EXCLUDED = {"full_ip": ("PPP and TCP/IP stack", ["ppp_", "tcp_", "http_"])}


def symbols(profile: str) -> set[str] | None:
    elf = BUILD / f"m17link-{profile}" / "rfoundry_dm32.elf"
    if not elf.exists():
        return None
    out = subprocess.run([str(NM), str(elf)], capture_output=True, text=True, check=True).stdout
    return {f[2] for f in (l.split() for l in out.splitlines()) if len(f) == 3}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "docs/phase16-1/data/feature_matrix.json"))
    ap.add_argument("--profiles", default=",".join(PROFILES))
    a = ap.parse_args()
    profiles = [p for p in a.profiles.split(",") if p]
    rows, bad = {}, []
    for p in profiles:
        syms = symbols(p)
        if syms is None:
            rows[p] = {"built": False}
            bad.append(f"{p}: not built")
            continue
        r = {"built": True, "mandatory": {}, "excluded": {}}
        for fid, (_t, need, _e) in MANDATORY.items():
            missing = [s for s in need if s not in syms]
            r["mandatory"][fid] = "linked" if not missing else "MISSING " + ",".join(missing)
            if p in NOT_IN.get(fid, {}):
                r["mandatory"][fid] = NOT_IN[fid][p] if missing else "linked"
                continue
            if missing:
                bad.append(f"{p}: {fid} missing {missing}")
        excl = dict(LEAN_EXCLUDED, **(LEAN_ONLY_EXCLUDED if p == "m17link-lean" else {}))
        for fid, (_t, prefixes) in {**LEAN_EXCLUDED, **LEAN_ONLY_EXCLUDED}.items():
            hits = sorted(s for s in syms if s.startswith(tuple(prefixes)))
            r["excluded"][fid] = "absent" if not hits else f"linked ({len(hits)} symbols)"
            if p in LEAN and fid in excl and hits:
                bad.append(f"{p}: {fid} should be absent, found {hits[:3]}")
        rows[p] = r
    doc = {"kind": "STATIC ANALYSIS (linked symbols of built images); not HARDWARE VERIFIED",
           "features": {k: {"title": t, "symbols": s, "evidence": e} for k, (t, s, e) in MANDATORY.items()},
           "lean_excluded": {k: {"title": t, "prefixes": s} for k, (t, s) in {**LEAN_EXCLUDED, **LEAN_ONLY_EXCLUDED}.items()},
           "profiles": rows, "problems": bad}
    pathlib.Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(a.out).write_text(json.dumps(doc, indent=1) + "\n")
    for b in bad:
        print("FAIL", b)
    print(f"{len(profiles)} profiles, {len(MANDATORY)} mandatory features, {len(bad)} problems")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
