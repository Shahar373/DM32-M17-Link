# SPDX-License-Identifier: MIT
"""What the FP3 packer refuses, what the fixture kit holds, and that the kits of FP2 and FP2.1 are as they were (HOST, SYNTHETIC)."""
import hashlib
import json
import pathlib
import subprocess
import zipfile

import pytest

import make_fp3_kit as mk

ROOT = pathlib.Path(__file__).resolve().parents[2]
C = json.loads((ROOT / "tools/fp3-kit/candidate.json").read_text(encoding="utf-8"))


RX, TRX = C["rx-only"], C["bidirectional"]


def pinned():
    """a complete common release manifest (made up)"""
    r = mk.pins.load()
    x = "a" * 40
    r.update(state="PINNED", integration={"branch": mk.pins.BRANCH, "commit": x}, gateway={"branch": "b", "commit": x, "version": "0.1.0"}, kit={"content_sha256": "b" * 64})
    r["host_interface"].update(contract_revision=3, contract_sha256="c" * 64, hdraw_version=1, hd_live_usb={"state": "DEFINED", "since_revision": 3})
    for v in r["findings"].values():
        v.update(closed_in=x, evidence="x")
    return r


def full(cap="rx-only", **change):
    C = {"rx-only": RX, "bidirectional": TRX}[cap]
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    c = dict(json.loads(json.dumps(C)), state="APPROVED", source_branch="integration/field-preview-3", source_commit=head, profile=mk.KINDS[cap]["profile"], image_sha256="1" * 64, image_bytes=1,
             must_contain={k: head for k in C["must_contain"]}, approved_by_operator="2026-12-31",
             verification={k: {"result": "PASS", "evidence": "x"} for k in C["verification"]})
    return dict(c, **change)


@pytest.mark.parametrize("cap", ["rx-only", "bidirectional"])
def test_the_record_in_the_repository_is_honest(cap):
    """While no final firmware exists the record says so. A later candidate must be complete."""
    c = C[cap]
    if c["state"] == "PENDING":
        with pytest.raises(SystemExit, match="no final FP3 firmware"):
            mk.gate(c, cap, mk.pins.load())
    else:
        assert not mk.missing(c, cap) and (c["state"] == "BUILT" or not mk.unapproved(c))


def test_a_repaired_build_gets_a_file_of_its_own():
    """KIT-03: 'prepare' overwrites nothing, so the next build's merged image must not have the name of the one before it."""
    a, b = (mk.release("APPROVED", full(source_commit=x * 40), "rx-only")["runner"]["merged"] for x in "12")
    assert a != b and "1111111" in a and "2222222" in b and a.endswith("-MERGED-RADIO-{radio}.bin")


def test_a_kind_that_is_not_defined_cannot_be_packed(monkeypatch):
    """Everything recorded and approved, and still no kit while a part of the intended firmware has no definition to check it by."""
    monkeypatch.setitem(mk.KINDS, "bidirectional", dict(mk.KINDS["bidirectional"], undefined=["HD LIVE transmission"]))
    with pytest.raises(SystemExit, match="does not define yet: HD LIVE transmission"):
        mk.gate(full("bidirectional"), "bidirectional", pinned())
    monkeypatch.setitem(mk.KINDS, "bidirectional", dict(mk.KINDS["bidirectional"], undefined=[]))
    assert mk.gate(full("bidirectional"), "bidirectional", pinned()) == "APPROVED"
    assert "bidirectional" in TRX["must_contain"] and "transmit_permission_and_emission_decision" in TRX["verification"]


@pytest.mark.parametrize("change,text", [
    ({"state": "PENDING"}, "no final FP3 firmware"), ({"source_commit": "abc"}, "not a full commit"), ({"image_sha256": None}, "image_sha256 is not set"),
    ({"image_sha256": mk.known_images()[1]["sha256"]}, "older release's image"), ({"image_sha256": mk.known_images()[2]["sha256"]}, "older release's image"),
    ({"profile": "m17link-preview-rc2-fp21"}, "is not m17link-fp3-hd-lab"), ({"profile": "m17link-fp3-hd-lab-ref"}, "is not m17link-fp3-hd-lab"),
    ({"profile": "m17link-fp3-full"}, "the rx-only image"),
    ({"must_contain": {"fp21": "1", "hd_lab": None}}, "'hd_lab'"), ({"source_branch": "integration/fp3-hd-lab"}, "is not integration/field-preview-3"), ({"approved_by_operator": None}, "approved_by_operator"),
    ({"verification": dict(full()["verification"], licence_decision_recorded={"result": "PASS", "evidence": None})}, "names no evidence")])
def test_gate(change, text, capsys):
    with pytest.raises(SystemExit, match=text):
        mk.gate(full(**change), "rx-only", pinned())


def test_gate_passes_only_a_complete_record():
    assert mk.gate(full(), "rx-only", pinned()) == "APPROVED"
    assert mk.gate(full(state="BUILT", approved_by_operator=None), "rx-only", pinned()) == "UNVERIFIED"


def test_data_only_belongs_to_the_bidirectional_kind_alone(monkeypatch):
    """FP2.1 leaves DATA ONLY out. The bidirectional image has it, so its absence is not asked there; for the rest the rule stays."""
    name, seen = next(k for k in mk.gen.ABSENT if "DATA ONLY" in k), {}
    before = mk.gen.ABSENT
    for cap in mk.KINDS:
        monkeypatch.setattr(mk.gen, "main", lambda argv, cap=cap: seen.setdefault(cap, set(mk.gen.ABSENT)) and 0)
        monkeypatch.setattr(mk, "tool_files", lambda rf: {})
        mk.pack("FIXTURE", C[cap], cap, ["--rf-repo", "x"])
        assert mk.gen.ABSENT is before
    assert seen["rx-only"] == set(before) and seen["bidirectional"] == set(before) - {name}
    assert mk.KINDS["bidirectional"]["flags"]["M17LINK_DATAONLY"] == "1" and mk.KINDS["rx-only"]["flags"]["M17LINK_DATAONLY"] is None


def test_a_function_in_the_hot_section_is_found_and_not_missed_when_it_must_be_absent(monkeypatch):
    """The real images have IMBE in .text.hot (seen on builds of 36e44c3 and 722ce9c)."""
    got, before = [], mk.gen.linked
    m = "Linker script and memory map\n .text.hot.imbe_dec_frame\n .text.cold.aplm_x\n .rodata.m17hd_data_hooks\n"
    monkeypatch.setattr(mk.gen, "main", lambda argv: got.extend(mk.gen.linked(m, p) for p in ("imbe_dec_frame", r"(aplm_\w+|do_accept)", "m17hd_data_hooks", "dec_frame")) or 0)
    monkeypatch.setattr(mk, "tool_files", lambda rf: {})
    mk.pack("FIXTURE", RX, "rx-only", ["--rf-repo", "x"])
    assert got == [True, True, False, False] and mk.gen.linked is before


def test_a_build_of_one_branch_is_not_fp3():
    c = full()
    mk.contains(c, str(ROOT))
    with pytest.raises(SystemExit, match="does not contain hd_lab"):
        mk.contains(dict(c, must_contain=dict(c["must_contain"], hd_lab="0" * 40)), str(ROOT))


def test_another_build_than_the_recorded_one(tmp_path, monkeypatch):
    (tmp_path / "rfoundry_dm32.bin").write_bytes(b"\x80\xc0\x20\x70 another build")
    (tmp_path / "c.json").write_text(json.dumps({"rx-only": full()}), encoding="utf-8")
    (tmp_path / "r.json").write_text(json.dumps(pinned()), encoding="utf-8")
    monkeypatch.setattr(mk.pins, "disagree", lambda *a: [])
    with pytest.raises(SystemExit, match="is not the image in candidate.json"):
        mk.main(["rx-only", "--candidate", str(tmp_path / "c.json"), "--pins", str(tmp_path / "r.json"), "--rf-repo", "x", "--out", str(tmp_path / "o.zip"), "--source", str(ROOT), "--build1", str(tmp_path)])
    assert not (tmp_path / "o.zip").exists()


def test_the_fixture_kit(kit_zip):
    z = zipfile.ZipFile(kit_zip)
    names = [n.split("/", 1)[1] for n in z.namelist()]
    assert {n.split("/")[0] for n in z.namelist()} == {"M17Link-FP3-RX-FIXTURE-Kit"}
    assert [n for n in names if n.endswith((".bin", ".elf", ".hex"))] == ["M17Link-FP3-RX-FIXTURE-APP-ONLY.bin"]
    assert {"FP3.ps1", "FP3.bat", "fp3_kit.py", "fp2_kit.py", "fp3_preflight.py", "fp3_profiles.json", "INSTALL_HE.md", "ROLLBACK_HE.md", "ACCEPTANCE_WORKBOOK_EXTENDED_HE.xlsx", "BACKUP_RADIO_B_HE.md", "RELEASE_MANIFEST.json"} <= set(names)
    assert not [n for n in names if "stubtool" in n], "no flashing tool in the kit"
    man = json.loads(z.read("M17Link-FP3-RX-FIXTURE-Kit/BUILD_MANIFEST.json"))
    assert man["label"] == "SYNTHETIC" and man["release"]["candidate"]["state"] == "FIXTURE" and man["public_release"] is False
    img = z.read("M17Link-FP3-RX-FIXTURE-Kit/M17Link-FP3-RX-FIXTURE-APP-ONLY.bin")
    assert img[4:13] == b"SYNTHETIC" and hashlib.sha256(img).hexdigest() not in {x["sha256"] for x in mk.known_images()}
    for n in ("fp3_kit.py", "fp2_kit.py"):
        assert b"import serial" not in z.read("M17Link-FP3-RX-FIXTURE-Kit/" + n)
    ps = z.read("M17Link-FP3-RX-FIXTURE-Kit/FP3.ps1")
    ps.decode("ascii")                      # PowerShell 5.1 reads a file without a BOM in the ANSI code page


def test_the_older_kits_are_as_they_were():
    """The operator uses them: the way back to FP2 depends on them. A change there is made on purpose, and then recorded here."""
    rec = json.loads((ROOT / "tests/fp3_kit/older_kits.json").read_text(encoding="utf-8"))["files"]
    now = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
           for d in ("tools/fp2", "tools/fp21", "docs/field-preview-2") for p in sorted((ROOT / d).rglob("*")) if p.is_file() and "__pycache__" not in p.parts}
    for n in ("INSTALL_HE.md", "ROLLBACK_HE.md", "ACCEPTANCE_HE.md", "lab_kit_manifest.json"):
        now["docs/field-preview-2.1/" + n] = hashlib.sha256((ROOT / "docs/field-preview-2.1" / n).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    assert now == rec


def test_the_instructions_use_the_kit_as_it_is():
    """Every kit command in the Hebrew instructions is one that fp3_kit.py has, and each radio's commands stay in its own folder."""
    import re
    src = (ROOT / "tools/fp3-kit/kit/fp3_kit.py").read_text(encoding="utf-8")
    options, commands = set(re.findall(r'"(--[a-z-]+)"', src)), set(re.findall(r'\("([a-z]+)", cmd_', src))
    n = 0
    for name in ("INSTALL_HE.md", "ROLLBACK_HE.md", "BACKUP_RADIO_B_HE.md"):
        text = (ROOT / "docs/fp3-kit" / name).read_text(encoding="utf-8")
        assert text.count('<div dir="rtl">') == text.count("</div>") == 1 and "placeholder" not in text
        for line in re.findall(r"\.\\FP3\.bat ([^`\n]+)", text):
            w = line.split()
            assert w[0] in commands and {x for x in w if x.startswith("--")} <= options, line
            n += 1
        for line in re.findall(r"^py .*--write-app.*$", text, re.M):
            assert len({"dm32-b" in x for x in re.findall(r"C:\\\S+", line)}) == 1 and not re.search(r"--force|--replace|--attach|--boot|q128", line), line
    assert n > 15
