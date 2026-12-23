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


def full(**change):
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    c = dict(json.loads(json.dumps(C)), state="APPROVED", source_branch="integration/fp3-x", source_commit=head, profile="m17link-fp3-rc1", image_sha256="1" * 64, image_bytes=1,
             must_contain={"fp21": head, "hd_lab": head, "gateway": head}, approved_by_operator="2026-12-31",
             verification={k: {"result": "PASS", "evidence": "x"} for k in C["verification"]})
    return dict(c, **change)


def test_the_record_in_the_repository_is_honest():
    """While no final firmware exists the record says so. A later candidate must be complete."""
    if C["state"] == "PENDING":
        with pytest.raises(SystemExit, match="no final FP3 firmware"):
            mk.gate(C)
    else:
        assert not mk.missing(C) and (C["state"] == "BUILT" or not mk.unapproved(C))


@pytest.mark.parametrize("change,text", [
    ({"state": "PENDING"}, "no final FP3 firmware"), ({"source_commit": "abc"}, "not a full commit"), ({"image_sha256": None}, "image_sha256 is not set"),
    ({"image_sha256": mk.known_images()[1]["sha256"]}, "older release's image"), ({"image_sha256": mk.known_images()[2]["sha256"]}, "older release's image"),
    ({"profile": "m17link-preview-rc2-fp21"}, "older release's"), ({"profile": "m17link-fp3-hd-lab"}, "laboratory image"),
    ({"must_contain": {"fp21": "1", "hd_lab": "1", "gateway": None}}, "'gateway'"), ({"approved_by_operator": None}, "approved_by_operator"),
    ({"verification": dict(full()["verification"], licence_decision_recorded={"result": "PASS", "evidence": None})}, "names no evidence")])
def test_gate(change, text, capsys):
    with pytest.raises(SystemExit, match=text):
        mk.gate(full(**change))


def test_gate_passes_only_a_complete_record():
    assert mk.gate(full()) == "APPROVED"
    assert mk.gate(full(state="BUILT", approved_by_operator=None)) == "UNVERIFIED"


def test_a_build_of_one_branch_is_not_fp3():
    c = full()
    mk.contains(c, str(ROOT))
    with pytest.raises(SystemExit, match="does not contain hd_lab"):
        mk.contains(dict(c, must_contain=dict(c["must_contain"], hd_lab="0" * 40)), str(ROOT))


def test_another_build_than_the_recorded_one(tmp_path):
    (tmp_path / "rfoundry_dm32.bin").write_bytes(b"\x80\xc0\x20\x70 another build")
    (tmp_path / "c.json").write_text(json.dumps(full()), encoding="utf-8")
    with pytest.raises(SystemExit, match="is not the image in candidate.json"):
        mk.main(["--candidate", str(tmp_path / "c.json"), "--rf-repo", "x", "--out", str(tmp_path / "o.zip"), "--source", str(ROOT), "--build1", str(tmp_path)])
    assert not (tmp_path / "o.zip").exists()


def test_the_fixture_kit(kit_zip):
    z = zipfile.ZipFile(kit_zip)
    names = [n.split("/", 1)[1] for n in z.namelist()]
    assert {n.split("/")[0] for n in z.namelist()} == {"M17Link-FP3-FIXTURE-Kit"}
    assert [n for n in names if n.endswith((".bin", ".elf", ".hex"))] == ["M17Link-FP3-FIXTURE-APP-ONLY.bin"]
    assert {"FP3.ps1", "FP3.bat", "fp3_kit.py", "fp2_kit.py", "INSTALL_HE.md", "ROLLBACK_HE.md", "ACCEPTANCE_WORKBOOK_HE.xlsx"} <= set(names)
    assert not [n for n in names if "stubtool" in n], "no flashing tool in the kit"
    man = json.loads(z.read("M17Link-FP3-FIXTURE-Kit/BUILD_MANIFEST.json"))
    assert man["label"] == "SYNTHETIC" and man["release"]["candidate"]["state"] == "FIXTURE" and man["public_release"] is False
    img = z.read("M17Link-FP3-FIXTURE-Kit/M17Link-FP3-FIXTURE-APP-ONLY.bin")
    assert img[4:13] == b"SYNTHETIC" and hashlib.sha256(img).hexdigest() not in {x["sha256"] for x in mk.known_images()}
    for n in ("fp3_kit.py", "fp2_kit.py"):
        assert b"import serial" not in z.read("M17Link-FP3-FIXTURE-Kit/" + n)
    ps = z.read("M17Link-FP3-FIXTURE-Kit/FP3.ps1")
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
    for name in ("INSTALL_HE.md", "ROLLBACK_HE.md"):
        text = (ROOT / "docs/fp3-kit" / name).read_text(encoding="utf-8")
        assert text.count('<div dir="rtl">') == text.count("</div>") == 1 and "placeholder" not in text
        for line in re.findall(r"\.\\FP3\.bat ([^`\n]+)", text):
            w = line.split()
            assert w[0] in commands and {x for x in w if x.startswith("--")} <= options, line
            n += 1
        for line in re.findall(r"^py .*--write-app.*$", text, re.M):
            assert len({"dm32-b" in x for x in re.findall(r"C:\\\S+", line)}) == 1 and not re.search(r"--force|--replace|--attach|--boot|q128", line), line
    assert n > 15
