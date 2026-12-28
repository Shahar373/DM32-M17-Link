# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""HOST tests of the FP3.1 dedicated and engineering profiles (docs/fp31/s3/OPTIMIZATION.md).

The tests that need the firmware's sources use a prepared tree (M17LINK_FW_TREE, or firmware/_work/pr after
`firmware/scripts/build_profiles.sh --prepare`) and are skipped without one."""

from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
TREE = pathlib.Path(os.environ.get("M17LINK_FW_TREE", ROOT / "firmware/_work/pr"))
NEW = ("m17link-dedicated", "m17link-engineering")

have_tree = (TREE / "config/features.mk").exists() and "CONFIG_M17LINK_HEBREW_ONLY" in (TREE / "config/features.mk").read_text()
needs_tree = pytest.mark.skipif(not have_tree, reason="no prepared firmware tree with overlay 3100")


def profile(name: str) -> dict[str, str]:
    """The profile's make variables; the last one given wins, as in make"""
    out = subprocess.run([str(ROOT / "firmware/scripts/build_profiles.sh"), "--vars", name], capture_output=True, text=True, check=True)
    return dict(v.split("=", 1) for v in out.stdout.split())


def test_the_rollback_profile_has_none_of_the_new_switches():
    v = profile("m17link-fp3-full")
    for k in ("CONFIG_M17LINK_HEBREW_ONLY", "CONFIG_DMR_DATA_ALARM_ONLY", "CONFIG_M17LINK_UI_STACK_128", "CONFIG_LANG_DEFAULT_HE"):
        assert k not in v


def test_the_corrected_stream_end_is_in_fp3_full_and_what_derives_from_it():
    """S8-74, by the owner's decision of 2026-12-28; not named and so unchanged: m17link-fp3-base and every other profile"""
    text = {n: subprocess.run([str(ROOT / "firmware/scripts/build_profiles.sh"), "--vars", n], capture_output=True, text=True, check=True).stdout.split() for n in re.findall(r"^\t([a-z0-9][a-z0-9-]*)\)", (ROOT / "firmware/scripts/build_profiles.sh").read_text(), re.M)}
    have = {n: v.count("CONFIG_M17LINK_STREAM_END=y") for n, v in text.items() if any("STREAM_END" in x for x in v)}
    assert have == {n: 1 for n in ("m17link-fp3-full", "m17link-engineering", "m17link-dedicated", "m17link-dedicated-gate")}


@pytest.mark.parametrize("name", NEW)
def test_protections_stay_on(name):
    v = profile(name)
    assert v["M17LINK_PROFILE"] == name
    for k in ("CONFIG_M17LINK_TX_GUARD", "CONFIG_M17LINK_STACK_DIAG", "CONFIG_M17LINK_CSMA_DIAG", "CONFIG_M17LINK_HD_TX", "CONFIG_M17LINK_HD_SERIAL"):
        assert v[k] == "y"
    assert v["CONFIG_M17LINK_DEVDIAG"] == "2"
    # what protects or recovers the radio is on by the board's default: no profile may switch it off
    for k in ("CONFIG_CRASH_LOG", "CONFIG_CRASH_SCREEN", "CONFIG_WATCHDOG", "CONFIG_DMR_EMERGENCY", "CONFIG_CPS_FAST", "CONFIG_DIAG", "CONFIG_FAULT_TRACE"):
        assert v.get(k, "y") == "y"


def test_engineering_is_dedicated_plus_the_bench_tools():
    d, e = profile("m17link-dedicated"), profile("m17link-engineering")
    differ = {k for k in d.keys() | e.keys() if d.get(k) != e.get(k)}
    assert differ == {"M17LINK_PROFILE", "CONFIG_M17LINK_AUDIO_TEST", "CONFIG_M17LINK_AUDIO_TEST_POOL", "CONFIG_M17LINK_HD_SELF",
                      "CONFIG_GPS_SKY", "CONFIG_DEBUG_MEM"}


def test_no_stack_floor_is_below_the_installed_firmware():
    floors = json.loads((ROOT / "firmware/stack_floors.json").read_text())["floors"]
    for name in NEW:
        assert floors[name].keys() == floors["m17link-fp3-full"].keys()
        for task, least in floors["m17link-fp3-full"].items():
            assert floors[name][task] >= least, (name, task)
        assert floors[name]["ui"] >= least + 500


@needs_tree
def test_hebrew_only_table_has_the_hebrew_and_keeps_the_rest(tmp_path):
    """Every key shows what the two-language build shows in Hebrew (the translation, or the English where there is none), with the words
    of core/m17link/he_only.po (overlay 3200) in place of the catalog's own"""
    code = """
import sys; sys.path.insert(0, 'tools')
import i18n
i18n.hebrew_compact = True
read_po = i18n.read_po
def with_own_words(path, *a, **k):
    head, body = read_po(path, *a, **k)
    return head, i18n.hebrew_only_body(body) if str(path).endswith('/he.po') else body
i18n.read_po = with_own_words
ids, translated, en, langs = i18n.tables()
he = next(l for l in langs if l[0] == 'he')
both = {k: i18n.tr(ids, translated, en, he, k) for k in ids}
i18n.read_po = read_po
i18n.hebrew_only = True
ids2, translated2, one, langs2 = i18n.tables()
assert ids2 == ids and all(not l[5] for l in langs2)
bad = [k for k in ids if i18n.lookup(one[0], one[1], ids[k]) != both[k]]
assert not bad, bad[:5]
print(len(ids), len(en[0]) + len(he[6]), len(one[0]))
"""
    r = subprocess.run([sys.executable, "-c", code], cwd=TREE, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    keys, before, after = map(int, r.stdout.split())
    assert keys > 2000 and after < before - 25000


@needs_tree
@pytest.mark.skipif(shutil.which("gcc") is None, reason="no C compiler")
def test_emergency_alarm_is_the_same_without_the_data_service(tmp_path):
    """The alarm's transmissions, their times and the events: byte for byte the full service's. Data packets are no longer answered"""
    gen = tmp_path / "gen"
    gen.mkdir()
    subprocess.run([sys.executable, "tools/i18n.py", "--gen", str(gen / "lang_tables.h")], cwd=TREE, check=True, capture_output=True)
    src = ["core/dmr/dmrDataService.c", "core/dmr/dmrData.c", "core/hotspot/dmrDataFrame.c", "core/dmr/fec/dmrFec.c", "core/dmr/fec/dmrSoftComb.c",
           "core/dmr/dmrLrrp.c", "core/dmr/dmr_emergency.c", "core/dmr/call/dmr_lc.c", "core/position/nmea.c"]
    off = ["TMS", "SMS", "ARS", "LRRP", "SIGNALING"]
    out = {}
    for only in (0, 1):
        exe = tmp_path / f"alarm{only}"
        subprocess.run(["gcc", "-std=gnu99", "-g", "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-Icore", "-Idrivers", "-Ihal", f"-I{gen}",
                        "-D__attribute__(x)=", f"-DCONFIG_DMR_DATA_ALARM_ONLY={only}", "-DCONFIG_DMR_EMERGENCY=1", "-DCONFIG_CRASH_REPORT=0", "-DCONFIG_ZONE_SHARE=0",
                        *[f"-DCONFIG_DMR_{f}=0" for f in off], "-o", str(exe), str(ROOT / "tests/fp31_firmware/native/dmr_alarm_trace.c"), *src, "-lm"],
                       cwd=TREE, check=True)
        out[only] = [subprocess.run([str(exe), *a], capture_output=True, text=True, check=True).stdout for a in ([], ["packets"])]
    assert out[0][0] == out[1][0]
    assert out[0][0].count(" tx emergency") > 15 and out[0][0].rstrip().endswith("end")
    assert out[0][1].endswith("answers=1\n") and out[1][1].endswith("answers=0\n")


def test_the_preflight_allows_the_one_feature_removed_by_design_and_nothing_else(tmp_path):
    lean = ["DMR_IP_GATEWAY", "NET_PPP"]

    def report(name, features, *extra):
        items = [{"area": "firmware", "status": "PASS", "check": "board"},
                 {"area": "firmware", "status": "FAIL", "check": "required features missing: " + ", ".join(features)}, *extra]
        (tmp_path / name).write_text(json.dumps({"items": items}))
        return str(tmp_path / name)

    def check(*args):
        return subprocess.run([sys.executable, str(ROOT / "tools/fp3/check_fp31_preflight.py"), report("lean", lean), report("image", *args)],
                              capture_output=True).returncode
    assert check([*lean, "BCAST_FM"]) == 0
    assert check(lean) == 1                                      # it should be missing
    assert check([*lean, "BCAST_FM", "WATCHDOG"]) == 1
    assert check([*lean, "BCAST_FM"], {"area": "profile", "status": "FAIL", "check": "TX guard"}) == 1
