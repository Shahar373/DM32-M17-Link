# SPDX-License-Identifier: MIT
"""The FP3 preflight proves the firmware kind a kit is meant to hold. A failed check is never passed over (HOST, SYNTHETIC)."""
import json
import subprocess
import sys
import zipfile

import pytest

KINDS = ("rx-only", "bidirectional")


@pytest.fixture(scope="module")
def kits(kit_zip, trx_zip, tmp_path_factory):
    out = {}
    for kind, z in zip(KINDS, (kit_zip, trx_zip)):
        d = tmp_path_factory.mktemp("k")
        zipfile.ZipFile(z).extractall(d)
        out[kind] = next(d.iterdir())
    return out


def run(kit, tmp_path, build=None, change=None, original=False):
    """the preflight of 'kit' on the image of 'build', after a change to its (flags, map); returns its FAIL lines"""
    build, fw = build or kit, tmp_path / "fw"
    fw.mkdir(exist_ok=True)
    f = {n: (build / "firmware" / n).read_text(encoding="utf-8") for n in ("flags", "rfoundry_dm32.map", "version", "build_info")}
    if change:
        i, old, new = change
        assert old in f[i]
        f[i] = f[i].replace(old, new)
    for n, t in f.items():
        (fw / n).write_text(t, encoding="utf-8")
    (fw / "rfoundry_dm32.bin").write_bytes(next(build.glob("*APP-ONLY.bin")).read_bytes())
    tool = "m17link/tools/preflight/m17link_preflight.py" if original else "fp3_preflight.py"
    p = subprocess.run([sys.executable, "-I", "-X", "utf8", str(kit / tool), "--rxtx", "--release-only", "--firmware", str(fw), "--json", str(tmp_path / "r.json")], capture_output=True)
    assert (tmp_path / "r.json").is_file(), p.stderr.decode()
    items = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["items"]
    return [i["check"] for i in items if i["status"] == "FAIL" and not i["check"].startswith("required features missing: DMR_IP")], items


@pytest.mark.parametrize("kind", KINDS)
def test_the_intended_kind_is_proven(kits, tmp_path, kind):
    bad, items = run(kits[kind], tmp_path)
    assert not bad
    proven = [i["check"] for i in items if i["status"] == "PASS" and i["check"].startswith(kind + ":")]
    assert len(proven) >= 5 and any("transmit entry" in x for x in proven)
    assert any("NOT DEFINED YET" in i["check"] for i in items) == (kind == "bidirectional" and bool(json.loads((kits[kind] / "fp3_profiles.json").read_text())[kind]["undefined"]))


def test_an_image_of_the_other_kind_fails(kits, tmp_path):
    bad, _ = run(kits["rx-only"], tmp_path, kits["bidirectional"])
    assert any("THIS IMAGE MAY TRANSMIT" in x for x in bad) and any("found hrc7000_air_tx_begin" in x for x in bad) and any("M17LINK_RF_LOCK=not set" in x for x in bad)
    bad, _ = run(kits["bidirectional"], tmp_path, kits["rx-only"])
    assert any("it is the locked stub" in x for x in bad) and any("M17LINK_RF_LOCK=1" in x for x in bad) and any("standard M17 transmission" in x for x in bad)


def test_the_shared_preflight_still_says_no_to_a_locked_image(kits, tmp_path):
    """It asks the other question. That answer is not hidden or tolerated: FP3's preflight asks the right one, with more proofs."""
    bad, _ = run(kits["rx-only"], tmp_path, original=True)
    assert any(x.startswith("radio TX entry is the real one") for x in bad) and any("TX guard" in x for x in bad)


def test_the_newer_shared_preflight_with_its_own_mode_for_a_locked_image(kits, tmp_path):
    """The firmware line's tool since f87f9d1 has --rf-locked and hands one more argument on. The kind chooses the mode."""
    r = subprocess.run(["git", "show", "f87f9d1:tools/preflight/m17link_preflight.py"], capture_output=True, cwd=str(__import__("pathlib").Path(__file__).parent.parent.parent))
    if r.returncode:
        pytest.skip("commit f87f9d1 is not in this clone")
    for kind, own in zip(KINDS, ("receive-only, transmitter locked build switches", "RX+TX (TX guard) build switches")):
        p = kits[kind] / "m17link/tools/preflight/m17link_preflight.py"
        old = p.read_bytes()
        p.write_bytes(r.stdout)
        try:
            bad, items = run(kits[kind], tmp_path)
            assert not bad and any(own in i["check"] for i in items)
            assert run(kits[kind], tmp_path, kits[KINDS[kind == "rx-only"]])[0], "an image of the other kind"
        finally:
            p.write_bytes(old)


FLAGS, MAP = "flags", "rfoundry_dm32.map"
EXTRA = "\n .text.hostlink_init\n"


@pytest.mark.parametrize("kind,change,text", [
    ("rx-only", (MAP, "0x4 build/synthetic/boards", "0x29c build/synthetic/boards"), "MAY TRANSMIT"),
    ("rx-only", (MAP, " .text.tx  ", " .text.ty  "), "not found"),
    ("rx-only", (MAP, EXTRA, "\n .text.hrc7000_dmr_tx_begin\n                0x03012000       0x40 x.o" + EXTRA), "found hrc7000_dmr_tx_begin"),
    ("rx-only", (MAP, EXTRA, "\n .text.drive_set.constprop.0\n                0x03012000       0x40 x.o" + EXTRA), "found drive_set"),
    ("rx-only", (MAP, EXTRA, "\n .ramfunc.text.hd_tx_start\n                0x03012000       0x40 x.o" + EXTRA), "found hd_tx_start"),
    ("rx-only", (MAP, ".text.m17link_tx_inhibited\n", ".text.gone\n"), "transmit inhibit is linked: missing m17link_tx_inhibited"),
    ("rx-only", (FLAGS, "-DCONFIG_M17LINK_RF_LOCK=1", ""), "M17LINK_RF_LOCK=not set"),
    ("bidirectional", (MAP, "0x29c build/synthetic/boards", "0x4 build/synthetic/boards"), "locked stub"),
    ("bidirectional", (MAP, ".text.m17link_remote_tx_grant\n", ".text.gone\n"), "missing m17link_remote_tx_grant"),
    ("bidirectional", (MAP, ".text.hdm_rx_frame\n", ".text.gone\n"), "HD DATA reception is linked: missing hdm_rx_frame"),
    ("rx-only", (MAP, EXTRA, "\n .text.m17hd_tx_frame\n                0x03012000       0x40 x.o" + EXTRA), "found m17hd_tx_frame"),
    ("rx-only", (MAP, EXTRA, "\n .text.m17hd_link_poll\n                0x03012000       0x40 x.o" + EXTRA), "found m17hd_link_poll"),
    ("rx-only", (FLAGS, "-DCONFIG_M17LINK_HD_RX=1", "-DCONFIG_M17LINK_HD_RX=1 -DCONFIG_M17LINK_HD_TX=1"), "M17LINK_HD_TX=1"),
    ("bidirectional", (MAP, ".text.m17hd_tx_frame\n", ".text.gone\n"), "HD LIVE transmission is linked: missing m17hd_tx_frame"),
    ("bidirectional", (MAP, ".text.m17hd_link_send\n", ".text.gone\n"), "HD DATA transmission is linked: missing m17hd_link_send"),
    ("bidirectional", (MAP, ".text.m17hd_voice_tap_take\n", ".text.gone\n"), "HD LIVE over USB is linked: missing m17hd_voice_tap_take"),
    ("bidirectional", (FLAGS, "-DCONFIG_M17LINK_HD_SERIAL=1", ""), "M17LINK_HD_SERIAL=not set"),
    ("rx-only", (FLAGS, "-DCONFIG_M17LINK_HD_RX=1", "-DCONFIG_M17LINK_HD_RX=1 -DCONFIG_M17LINK_HD_SERIAL=1"), "M17LINK_HD_SERIAL=1"),
    ("bidirectional", (MAP, ".text.radio_m17_hd_tx_prepare\n", ".text.gone\n"), "message slot of M17 is linked: missing radio_m17_hd_tx_prepare"),
    ("bidirectional", (FLAGS, "-DCONFIG_M17LINK_HD_TX=1", "-DCONFIG_M17LINK_HD_TX=0"), "M17LINK_HD_TX=0"),
    ("bidirectional", (FLAGS, "-DCONFIG_M17LINK_HD_RX=1", "-DCONFIG_M17LINK_HD_RX=0"), "M17LINK_HD_RX=0"),
    ("bidirectional", (FLAGS, "-DCONFIG_M17LINK_TX_GUARD=1", "-DCONFIG_M17LINK_TX_GUARD=0"), "M17LINK_TX_GUARD=0")])
def test_one_wrong_thing_fails(kits, tmp_path, kind, change, text):
    bad, _ = run(kits[kind], tmp_path, change=change)
    assert any(text in x for x in bad), bad


def test_an_undefined_part_fails_outside_a_fixture(kits, tmp_path):
    p = kits["bidirectional"] / "fp3_profiles.json"
    good = p.read_text(encoding="utf-8")
    d = json.loads(good)
    d["kit"], d["bidirectional"]["undefined"] = "UNVERIFIED", ["HD LIVE transmission"]
    p.write_text(json.dumps(d), encoding="utf-8")
    try:
        assert "bidirectional: NOT DEFINED YET, not checked: HD LIVE transmission" in run(kits["bidirectional"], tmp_path)[0]
    finally:
        p.write_text(good, encoding="utf-8")
