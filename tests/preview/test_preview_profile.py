# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 25B: the m17link-preview profile (docs/phase25b/PREVIEW_PROFILE.md) and the overlay that serves it.

Reads the profiles through `build_profiles.sh --vars` (no tree, no toolchain) and the overlay as text. HOST only.
  python -m pytest -q tests/preview
"""
import os
import re
import shutil
import subprocess

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCRIPT = os.path.join(ROOT, "firmware", "scripts", "build_profiles.sh")
OVERLAY = os.path.join(ROOT, "firmware", "overlays", "1200-m17link-preview-ui.patch")
NEW = ("CONFIG_M17LINK_PREVIEW_MENU", "CONFIG_M17LINK_BOOT")

pytestmark = pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX shell")


def _vars(profile, **env):
    e = {k: v for k, v in os.environ.items() if not k.startswith("M17LINK_")}
    e.update(env)
    r = subprocess.run(["sh", SCRIPT, "--vars", profile], capture_output=True, text=True, env=e, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout.split()


def _profiles():
    text = open(SCRIPT, encoding="utf-8").read()
    body = text[text.index("vars()"):]
    return sorted(set(re.findall(r"^\t([a-z0-9][a-z0-9-]*)\)\s", body, re.M)))


FP31 = ("m17link-engineering", "m17link-dedicated", "m17link-dedicated-gate")      # FP3 full in Hebrew alone, smaller (docs/fp31/s3/OPTIMIZATION.md); the last: a prototype (s3/WRITE_GATE.md)
FP3_FULL = "m17link-fp3-full"      # the RC1 evaluation candidate, it transmits (docs/fp3/FULL.md)
FP3_LAB = ("m17link-fp3-hd-lab-ref", "m17link-fp3-hd-lab")       # research, transmitter locked (docs/fp3/HD_LAB.md)
# m17link-preview-next is the RC1 Preview plus post-RC1 fixes (docs/phase27a/HEBREW_NOTIFICATION_BUG.md)
PREVIEW_FAMILY = ("m17link-preview", "m17link-preview-next", "m17link-preview-reliable", "m17link-preview-reliable-dataonly", "m17link-preview-reliable-roles",
                  "m17link-preview-rc21", "m17link-rc23-telemetry", "m17link-rc23-field", "m17link-rc23-c2",
                  "m17link-rc23-c4", "m17link-preview-rc2-fp2", "m17link-preview-rc2-fp21", "m17link-fp3-base", *FP3_LAB, FP3_FULL, *FP31)
NEXT = ["CONFIG_M17LINK_OWN_M17_INBOX=y", "CONFIG_M17LINK_GW_META=y", "CONFIG_M17LINK_POSREP=y",
        "CONFIG_M17LINK_RX_HOLD=y", "CONFIG_M17LINK_HOST_TX_IDLE=y", "CONFIG_M17LINK_STARTUP_TONE=y"]

RC1 = ["CONFIG_M17LINK_AUDIO_TEST=3", "CONFIG_M17LINK_AUDIO_TEST_POOL=8192", "CONFIG_M17LINK_DEVDIAG=2",
       "M17LINK_PROFILE=m17link-preview"]


def test_preview_is_lean_plus_four_switches():
    """Phase 25B Preview (M17LINK_PREVIEW_RC1 empty) = m17link-lean with the E.3 home, Messenger V2, the M17 screen
    and the boot screen: nothing else"""
    lean, pv = _vars("m17link-lean"), _vars("m17link-preview", M17LINK_PREVIEW_RC1="")
    added = sorted(set(pv) - set(lean))
    removed = sorted(set(lean) - set(pv))
    assert added == ["CONFIG_M17LINK_BOOT=1", "CONFIG_M17LINK_HOME=6", "CONFIG_M17LINK_MSG_V2=y",
                     "CONFIG_M17LINK_PREVIEW_MENU=y"], added
    assert removed == ["CONFIG_M17LINK_HOME=4"], removed


def test_preview_rc1_adds_exactly_audio_test_and_diagnostics():
    """Phase 27A: the profile as shipped is the Phase 25B Preview plus the Audio Test at level 3 with the 8 KB pool
    and the device diagnostics at level 2 (docs/phase27a/PREVIEW_CONFIGURATION.md), and nothing else"""
    base, pv = _vars("m17link-preview", M17LINK_PREVIEW_RC1=""), _vars("m17link-preview")
    assert sorted(set(pv) - set(base)) == sorted(RC1)
    assert sorted(set(base) - set(pv)) == []
    # the production limiter and the codec choice are not switches of this profile
    assert not any("LIMIT" in x for x in pv)


@pytest.mark.parametrize("profile", [p for p in _profiles() if p not in PREVIEW_FAMILY])
def test_other_profiles_have_no_audio_test_or_diagnostics(profile):
    v = " ".join(_vars(profile))
    for k in ("CONFIG_M17LINK_AUDIO_TEST", "CONFIG_M17LINK_DEVDIAG"):
        assert k not in v, f"{profile}: {k}"


@pytest.mark.parametrize("cap", ["CONFIG_M17=y", "CONFIG_M17_VOICE=y", "CONFIG_M17_PACKET=y", "CONFIG_LANG_HE=y",
                                 "CONFIG_M17LINK_HEBREW=y", "CONFIG_M17LINK_TX_GUARD=y", "CONFIG_M17LINK_C2_1600=y",
                                 "CONFIG_M17LINK_APPS=y", "CONFIG_M17LINK_KISS=y", "CONFIG_M17LINK_SPLASH=y"])
def test_preview_keeps_mandatory(cap):
    assert cap in _vars("m17link-preview")


def test_preview_keeps_analog_dmr_gps():
    """nothing turns FM, DMR voice or the GPS off (none of them has a switch the profile could set to n)"""
    v = " ".join(_vars("m17link-preview"))
    for bad in ("CONFIG_FM=n", "CONFIG_DMR=n", "CONFIG_GPS=n", "CONFIG_CRASH_REPORT=n", "CONFIG_M17LINK_RX_ONLY=y"):
        assert bad not in v, bad


@pytest.mark.parametrize("profile", [p for p in _profiles() if p not in PREVIEW_FAMILY])
def test_other_profiles_unchanged(profile):
    """no other profile gains a Phase 25B switch"""
    v = " ".join(_vars(profile))
    for k in NEW:
        assert k not in v, f"{profile}: {k}"


def test_preview_next_is_preview_plus_post_rc1_switches():
    """post-RC1: m17link-preview-next = the RC1 Preview (unchanged) plus exactly the post-RC1 switches"""
    pv, nx = _vars("m17link-preview"), _vars("m17link-preview-next")
    # the boot experience (overlay 1675): RC2-next shows the original Phase 11 screen (CONFIG_M17LINK_BOOT=0), RC1 the Preview 1 one
    assert sorted(set(nx) - set(pv)) == sorted(NEXT + ["M17LINK_PROFILE=m17link-preview-next", "CONFIG_M17LINK_BOOT=0"])
    assert sorted(set(pv) - set(nx)) == ["CONFIG_M17LINK_BOOT=1", "M17LINK_PROFILE=m17link-preview"]


def test_boot_experience_switches():
    """RC1 keeps the Preview 1 screen and has no melody; RC2-next has the Phase 11 screen and melody D; both can be changed"""
    rc1, nx = _vars("m17link-preview"), _vars("m17link-preview-next")
    assert "CONFIG_M17LINK_BOOT=1" in rc1 and not any(x.startswith("CONFIG_M17LINK_STARTUP_TONE") for x in rc1)
    assert "CONFIG_M17LINK_BOOT=0" in nx and "CONFIG_M17LINK_SPLASH=y" in nx and "CONFIG_M17LINK_SPLASH_MIN=y" in nx
    assert "CONFIG_M17LINK_STARTUP_TONE=y" in nx
    assert "CONFIG_M17LINK_STARTUP_TONE=n" in _vars("m17link-preview-next", M17LINK_STARTUP_TONE="n")
    assert "CONFIG_M17LINK_BOOT=1" in _vars("m17link-preview-next", M17LINK_PREVIEW_BOOT="CONFIG_M17LINK_BOOT=1")


def test_reliable_is_a_separate_profile():
    """overlay 1650: the experimental reliable-messaging switch is in its own profile; RC1 and RC2-next never carry it"""
    nx, rl = _vars("m17link-preview-next"), _vars("m17link-preview-reliable")
    assert sorted(set(rl) - set(nx)) == ["CONFIG_M17LINK_RELIABLE=y", "M17LINK_PROFILE=m17link-preview-reliable"]
    assert sorted(set(nx) - set(rl)) == ["M17LINK_PROFILE=m17link-preview-next"]
    for p in ("m17link-preview", "m17link-preview-next"):
        assert "CONFIG_M17LINK_RELIABLE" not in " ".join(_vars(p))


def test_rc23_is_roles_plus_rc23_only():
    """RC2.3 Phase B (overlay 1695): the experimental telemetry profile is reliable-roles plus CONFIG_M17LINK_RC23 and
    nothing else; no other profile carries the switch"""
    ro, rc = _vars("m17link-preview-reliable-roles"), _vars("m17link-rc23-telemetry")
    assert sorted(set(rc) - set(ro)) == ["CONFIG_M17LINK_RC23=y", "M17LINK_PROFILE=m17link-rc23-telemetry"]
    assert sorted(set(ro) - set(rc)) == ["M17LINK_PROFILE=m17link-preview-reliable-roles"]
    for p in _profiles():
        if p not in ("m17link-rc23-telemetry", "m17link-rc23-field", "m17link-rc23-c2", "m17link-rc23-c4", "m17link-preview-rc2-fp2", "m17link-preview-rc2-fp21", "m17link-fp3-base", *FP3_LAB, FP3_FULL, *FP31):
            assert "CONFIG_M17LINK_RC23" not in " ".join(_vars(p)), p


def test_rc23_field_is_rc21_plus_rc23_only():
    """RC2.3 Phase C1 (overlay 1696): Field Preview 1 (m17link-preview-rc21) plus CONFIG_M17LINK_RC23 and nothing else,
    whatever M17LINK_RC21_EXTRA holds"""
    fp, rf = _vars("m17link-preview-rc21"), _vars("m17link-rc23-field")
    assert sorted(set(rf) - set(fp)) == ["CONFIG_M17LINK_RC23=y", "M17LINK_PROFILE=m17link-rc23-field"]
    assert sorted(set(fp) - set(rf)) == ["M17LINK_PROFILE=m17link-preview-rc21"]


def test_rc23_c2_is_rc23_field_plus_tx_only():
    """RC2.3 Phase C2 (overlay 1697): the Phase C1 field image plus CONFIG_M17LINK_RC23_TX and nothing else; no other
    profile carries the transmit switch, so Field Preview 1 and the dry-run images cannot send a report"""
    rf, c2 = _vars("m17link-rc23-field"), _vars("m17link-rc23-c2")
    assert sorted(set(c2) - set(rf)) == ["CONFIG_M17LINK_RC23_TX=y", "M17LINK_PROFILE=m17link-rc23-c2"]
    assert sorted(set(rf) - set(c2)) == ["M17LINK_PROFILE=m17link-rc23-field"]
    for p in _profiles():
        if p not in ("m17link-rc23-c2", "m17link-rc23-c4", "m17link-preview-rc2-fp2", "m17link-preview-rc2-fp21", "m17link-fp3-base", *FP3_LAB, FP3_FULL, *FP31):      # c4 is c2 plus GWS1 receive (below)
            assert "CONFIG_M17LINK_RC23_TX" not in " ".join(_vars(p)), p


def test_rc23_c4_is_rc23_c2_plus_gws1_and_receive_events_only():
    """RC2.3 Phase C4 (overlay 1698): the Phase C2 image plus CONFIG_M17LINK_RC23_GWS1 (receive only); Phase C5 (overlay
    1701) adds CONFIG_M17LINK_RX_EVENT (cable protocol only) and nothing else; no other profile carries either switch"""
    c2, c4 = _vars("m17link-rc23-c2"), _vars("m17link-rc23-c4")
    assert sorted(set(c4) - set(c2)) == ["CONFIG_M17LINK_RC23_GWS1=y", "CONFIG_M17LINK_RX_EVENT=y", "M17LINK_PROFILE=m17link-rc23-c4"]
    assert sorted(set(c2) - set(c4)) == ["M17LINK_PROFILE=m17link-rc23-c2"]
    for p in _profiles():
        if p not in ("m17link-rc23-c4", "m17link-preview-rc2-fp2", "m17link-preview-rc2-fp21", "m17link-fp3-base", *FP3_LAB, FP3_FULL, *FP31):
            assert "CONFIG_M17LINK_RC23_GWS1" not in " ".join(_vars(p)), p
            assert "CONFIG_M17LINK_RX_EVENT" not in " ".join(_vars(p)), p


def test_fp2_is_rc23_c4_without_dataonly():
    """Field Preview 2: the RC2.3 C4 image with the experimental APL receiver off, and no other difference"""
    c4, fp = _vars("m17link-rc23-c4"), _vars("m17link-preview-rc2-fp2")
    assert sorted(set(fp) - set(c4)) == ["CONFIG_M17LINK_DATAONLY=n", "M17LINK_PROFILE=m17link-preview-rc2-fp2"]
    assert sorted(set(c4) - set(fp)) == ["CONFIG_M17LINK_DATAONLY=y", "M17LINK_PROFILE=m17link-rc23-c4"]


def test_fp21_is_fp2_plus_its_switch_only():
    """FP2.1 (overlay 1800): channel deletion and kept preferences behind one switch that no other profile carries"""
    fp, fp21 = _vars("m17link-preview-rc2-fp2"), _vars("m17link-preview-rc2-fp21")
    assert sorted(set(fp21) - set(fp)) == ["CONFIG_M17LINK_FP21=y", "M17LINK_PROFILE=m17link-preview-rc2-fp21"]
    assert sorted(set(fp) - set(fp21)) == ["M17LINK_PROFILE=m17link-preview-rc2-fp2"]
    for p in _profiles():
        if p not in ("m17link-preview-rc2-fp21", "m17link-fp3-base", *FP3_LAB, FP3_FULL, *FP31):       # fp3-base is FP2.1 made smaller (below)
            assert "CONFIG_M17LINK_FP21" not in " ".join(_vars(p)), p


def test_fp3_base_is_fp21_plus_the_savings_only():
    """FP3 resource study (overlay 2000, docs/fp3/RESOURCE_STUDY.md): the FP2.1 image with four switches that save flash and
    RAM, and no feature added or taken out; no other profile carries them, so every earlier image stays as it was"""
    fp21, fp3 = _vars("m17link-preview-rc2-fp21"), _vars("m17link-fp3-base")
    savings = [f"CONFIG_M17LINK_{s}=y" for s in ("COLD_RAM", "HE_COMPACT", "SHARED_POOL", "SMALL_LIBC")]
    assert sorted(set(fp3) - set(fp21)) == savings + ["M17LINK_PROFILE=m17link-fp3-base"]
    assert sorted(set(fp21) - set(fp3)) == ["M17LINK_PROFILE=m17link-preview-rc2-fp21"]
    for p in _profiles():
        if p not in ("m17link-fp3-base", *FP3_LAB, FP3_FULL, *FP31):
            assert not set(savings) & set(_vars(p)), p


def test_fp3_lab_profiles_are_fp3_base_plus_their_switches_only():
    """FP3 HD laboratory (overlay 2100, docs/fp3/HD_LAB.md): the reference is FP3's base with the transmitter locked, the
    laboratory is the reference with HD reception. Neither the lock nor HD DATA is in any other profile."""
    base, ref, lab = (_vars(p) for p in ("m17link-fp3-base", *FP3_LAB))
    hd = ["CONFIG_M17LINK_HD_DATA=y", "CONFIG_M17LINK_HD_RX=y", "CONFIG_M17LINK_HD_SELF=y"]
    assert sorted(set(ref) - set(base)) == ["CONFIG_M17LINK_RF_LOCK=y", "M17LINK_PROFILE=m17link-fp3-hd-lab-ref"]
    assert sorted(set(base) - set(ref)) == ["M17LINK_PROFILE=m17link-fp3-base"]
    assert sorted(set(lab) - set(ref)) == hd + ["M17LINK_PROFILE=m17link-fp3-hd-lab"]
    assert sorted(set(ref) - set(lab)) == ["M17LINK_PROFILE=m17link-fp3-hd-lab-ref"]
    for p in _profiles():
        if p not in FP3_LAB:
            assert "CONFIG_M17LINK_RF_LOCK=y" not in _vars(p), p
        if p not in (*FP3_LAB, FP3_FULL, *FP31):
            assert not {hd[0], hd[2]} & set(_vars(p)), p


def test_fp3_full_is_fp3_base_plus_hd_and_the_data_only_receiver():
    """FP3 full (overlay 2200, docs/fp3/FULL.md): nothing of FP2.1 is taken out, DATA ONLY comes back, and the switch that lets
    HD be sent is in no other profile"""
    base, full = _vars("m17link-fp3-base"), _vars(FP3_FULL)
    assert sorted(set(full) - set(base)) == ["CONFIG_M17LINK_DATAONLY=y", "CONFIG_M17LINK_HD_DATA=y", "CONFIG_M17LINK_HD_RX=y",
                                             "CONFIG_M17LINK_HD_SELF=y", "CONFIG_M17LINK_HD_SERIAL=y", "CONFIG_M17LINK_HD_TX=y",
                                             "CONFIG_M17LINK_STREAM_END=y", "M17LINK_PROFILE=m17link-fp3-full"]     # the last switch: S8-74
    assert sorted(set(base) - set(full)) == ["CONFIG_M17LINK_DATAONLY=n", "M17LINK_PROFILE=m17link-fp3-base"]
    for p in _profiles():
        if p not in (FP3_FULL, *FP31):
            assert not re.search("CONFIG_M17LINK_HD_(TX|SERIAL)", " ".join(_vars(p))), p


def test_fp3_fulls_texts_stay_out_of_every_other_image():
    """The Hebrew table goes into every image, less the names its Makefile omits (M17HS_, M17HF_): any other name would change them all"""
    text = open(os.path.join(ROOT, "firmware", "overlays", "2200-m17link-fp3-full.patch"), encoding="utf-8").read()
    names = re.findall(r'^\+msgctxt "(\w+)"', text, flags=re.M)
    assert len(names) > 30 and not [n for n in names if not n.startswith("M17HF_")]


def test_no_overlay_changes_a_file_we_own():
    """sync_tree.sh copies our sources on every run and the overlays go in once: a second run undid FP2.1's (CI, 1c509b2)"""
    fw = os.path.join(ROOT, "firmware")
    owned = {os.path.relpath(os.path.join(d, f), os.path.join(fw, "rf_tree")).replace(os.sep, "/")
             for d, _, fs in os.walk(os.path.join(fw, "rf_tree")) for f in fs}
    owned |= {"m17link_apps/" + f for f in os.listdir(os.path.join(fw, "apps"))}
    owned |= {"core/m17link/" + f for f in os.listdir(os.path.join(fw, "host_interface"))}
    for name in sorted(os.listdir(os.path.join(fw, "overlays"))):
        text = open(os.path.join(fw, "overlays", name), encoding="utf-8").read()
        assert not owned & set(re.findall(r"^\+\+\+ b/(\S+)", text, flags=re.M)), name


def test_roles_is_a_separate_experimental_profile():
    """overlay 1680: the Device role switch is in its own profile, on top of reliable; no other profile carries it"""
    rl, ro = _vars("m17link-preview-reliable"), _vars("m17link-preview-reliable-roles")
    assert sorted(set(ro) - set(rl)) == ["CONFIG_M17LINK_ROLE=y", "M17LINK_PROFILE=m17link-preview-reliable-roles"]
    assert sorted(set(rl) - set(ro)) == ["M17LINK_PROFILE=m17link-preview-reliable"]
    for p in ("m17link-preview", "m17link-preview-next", "m17link-preview-reliable"):
        assert "CONFIG_M17LINK_ROLE" not in " ".join(_vars(p))


def test_dataonly_is_a_separate_experimental_profile():
    """overlay 1670: the DATA ONLY receiver is in its own profile, on top of reliable messaging; no other profile has it"""
    rl, do = _vars("m17link-preview-reliable"), _vars("m17link-preview-reliable-dataonly")
    assert sorted(set(do) - set(rl)) == ["CONFIG_M17LINK_DATAONLY=y", "M17LINK_PROFILE=m17link-preview-reliable-dataonly"]
    assert sorted(set(rl) - set(do)) == ["M17LINK_PROFILE=m17link-preview-reliable"]
    for p in ("m17link-preview", "m17link-preview-next", "m17link-preview-reliable"):
        assert "CONFIG_M17LINK_DATAONLY" not in " ".join(_vars(p))


def test_rc1_preview_has_no_post_rc1_switch():
    v = " ".join(_vars("m17link-preview"))
    assert "CONFIG_M17LINK_OWN_M17_INBOX" not in v and "CONFIG_M17LINK_GW_META" not in v
    assert "CONFIG_M17LINK_POSREP" not in v
    assert "CONFIG_M17LINK_RX_HOLD" not in v and "CONFIG_M17LINK_HOST_TX_IDLE" not in v
    assert "CONFIG_M17LINK_STARTUP_TONE" not in v
    assert "CONFIG_M17LINK_RELIABLE" not in v


def test_boot_screen_can_be_left_out():
    v = _vars("m17link-preview", M17LINK_PREVIEW_BOOT="")
    assert not any(x.startswith("CONFIG_M17LINK_BOOT") for x in v)
    assert "CONFIG_M17LINK_SPLASH_MIN=y" in v
    assert "CONFIG_M17LINK_BOOT=3" in _vars("m17link-preview", M17LINK_PREVIEW_BOOT="CONFIG_M17LINK_BOOT=3")


def test_overlay_defaults_off():
    """the overlay's switches default to off, so a tree with it applied builds every other profile as before"""
    text = open(OVERLAY, encoding="utf-8").read()
    assert "+CONFIG_M17LINK_PREVIEW_MENU ?= n" in text
    assert "+CONFIG_M17LINK_BOOT ?= 0" in text
    assert "+CONFIG_M17LINK_BOOT_ART ?= n" in text


def test_overlay_number_in_session_range():
    for name in os.listdir(os.path.dirname(OVERLAY)):
        if "preview" in name:  # the Phase 27A integration overlay is 1500-m17link-rc1-integration
            assert 1200 <= int(name[:4]) <= 1299, name


def _code(path):
    """the C source without its comments (they explain what is left out, by name)"""
    src = open(path, encoding="utf-8").read()
    return re.sub(r"//[^\n]*|/\*.*?\*/", "", src, flags=re.S)


def test_boot_screen_has_no_private_data():
    src = _code(os.path.join(ROOT, "firmware", "rf_tree", "core", "ui", "m17l_boot.c"))
    for bad in ("callsign", "radio_id", "dmr_id", "serial", "codeplug", "ui_svc_setting", "hal_delay", "vTaskDelay",
                "malloc"):
        assert bad not in src, bad


def test_new_screens_never_transmit():
    """the M17 screen and the heard logic only read, open screens and switch the codec through the existing service"""
    for rel in ("core/m17link/m17link_m17menu.c", "core/ui/m17l_e3_heard.h", "core/ui/m17l_boot.c"):
        src = _code(os.path.join(ROOT, "firmware", "rf_tree", rel))
        for bad in ("radio_ptt", "radio_tx", "m17l_apps_send", "m17l_msgr_send", "radio_req_m17_stream_send",
                    "malloc", "calloc", "realloc"):
            assert bad not in src, f"{rel}: {bad}"


def test_rc21_is_reliable_roles_plus_dataonly_and_rc21():
    """RC2.1 (overlay 1690, docs/rc2-1/README.md): the develop equivalent of the RC2 combined candidate (reliable + roles
    + DATA ONLY) plus the RC2.1 switch, and nothing else; the RC1, RC2-next and RC2 candidate profiles are untouched"""
    base, rc = _vars("m17link-preview-reliable-roles"), _vars("m17link-preview-rc21")
    norm = [x.replace("m17link-preview-rc21", "m17link-preview-reliable-roles") for x in rc]
    assert sorted(set(norm) - set(base)) == ["CONFIG_M17LINK_DATAONLY=y", "CONFIG_M17LINK_RC21=y"]
    assert sorted(set(base) - set(norm)) == []
    for p in [p for p in PREVIEW_FAMILY if p not in ("m17link-preview-rc21", "m17link-rc23-field", "m17link-rc23-c2",
                                                     "m17link-rc23-c4", "m17link-preview-rc2-fp2", "m17link-preview-rc2-fp21", "m17link-fp3-base", *FP3_LAB, FP3_FULL, *FP31)]:  # rc23-field: below
        assert "CONFIG_M17LINK_RC21" not in " ".join(_vars(p)), p
