# SPDX-License-Identifier: MIT
"""Phase 27A follow-up: the RC1 image is identified by the final-build evidence, and the package and the build kit
hold to it (HOST). No firmware is built here: the image used is a synthetic stand-in of the right size."""
import hashlib
import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = ROOT / "docs/phase27a/data"
KIT = ROOT / "tools/phase27a/rc1_kit"
EVIDENCE = sorted(p for p in DATA.glob("final_build_*.json") if not p.name.endswith("_kit_check.json"))


def _ev():
    assert EVIDENCE, "no final-build evidence"
    return json.loads(EVIDENCE[-1].read_text(encoding="utf-8"))


def test_evidence_names_a_full_commit_and_a_full_hash():
    ev = _ev()
    c = ev["source"]["commit"]
    assert len(c) == 40 and all(ch in "0123456789abcdef" for ch in c)
    assert len(ev["image"]["sha256"]) == 64
    assert ev["image"]["file_name"] == f"M17Link-Preview-1-RC1-{c[:12]}.bin"
    assert EVIDENCE[-1].name == f"final_build_{c[:12]}.json"
    assert ev["build"]["make_vars"].startswith(f"RFOUNDRY_GIT_TIME={ev['source']['commit_time_unix']} ")
    assert ev["stack"]["gate"] == "PASS" and ev["warnings"] == [] and ev["stack"]["every_task_fits"]
    assert ev["public_release"] is False and ev["flashed"] is False
    assert len({b["image_sha256"] for b in ev["builds"]}) == 1 and ev["builds"][0]["image_sha256"] == ev["image"]["sha256"]


def test_evidence_commit_is_in_this_history():
    """the RC1 source is a commit of this repository (the rehearsal commit d510b66 never was)"""
    c = _ev()["source"]["commit"]
    r = subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", f"{c}^{{commit}}"], capture_output=True)
    if r.returncode != 0:
        pytest.skip("shallow checkout without the RC1 commit")
    t = subprocess.run(["git", "-C", str(ROOT), "log", "-1", "--format=%ct", c], capture_output=True, text=True)
    assert int(t.stdout) == _ev()["source"]["commit_time_unix"]


def test_kit_check_record_matches_the_evidence():
    ev = _ev()
    k = json.loads((DATA / f"final_build_{ev['source']['commit'][:12]}_kit_check.json").read_text())
    assert k["result"] == "MATCH"
    assert k["image_sha256"] == k["measured_image_sha256"] == ev["image"]["sha256"]
    assert k["image_bytes"] == ev["image"]["bytes"] and k["source_commit"] == ev["source"]["commit"]


def test_rehearsal_matrix_is_kept_as_history():
    m = json.loads((DATA / "rc1_matrix.json").read_text())
    assert m["source_commit"].startswith("d510b66")       # recorded as measured, not rewritten


def test_kit_reads_expected_values_only_from_the_evidence():
    s = (KIT / "build_rc1.sh").read_text()
    assert subprocess.run(["sh", "-n", str(KIT / "build_rc1.sh")]).returncode == 0
    ev = _ev()
    assert ev["image"]["sha256"] not in s and ev["source"]["commit"] not in s   # nothing hard-coded
    for word in ("--sha", "--accept", "--force", "--skip"):
        assert word not in s
    code = [ln for ln in s.splitlines() if not ln.lstrip().startswith("#")]
    for ln in code:   # no device access of any kind in the script's commands
        for word in ("/dev/tty", "/dev/serial", "stty", "picocom", "minicom", "screen /dev", "/dev/ttyS", "COM1", "COM4"):
            assert word not in ln, ln
    b = (KIT / "VERIFY_RC1_IMAGE.bat").read_bytes()
    assert b"\r\n" in b and b.count(b"\n") == b.count(b"\r\n")


def test_hebrew_build_guide_states_the_evidence_values():
    ev = _ev()
    t = (KIT / "README_BUILD_RC1_HE.md").read_text(encoding="utf-8")
    for v in (ev["source"]["commit"], ev["image"]["sha256"], ev["image"]["file_name"], f"{ev['image']['bytes']:,}"):
        assert v in t, v


def _package(tmp, *extra):
    return subprocess.run([sys.executable, str(ROOT / "tools/phase27a/make_package.py"), "--out", str(tmp), *extra],
                          capture_output=True, text=True)


def test_package_without_image_carries_the_evidence_and_the_kit(tmp_path):
    r = _package(tmp_path)
    assert r.returncode == 0, r.stderr
    pkg = tmp_path / "M17Link-Preview-1-RC1"
    ev = _ev()
    man = json.loads((pkg / "BUILD_MANIFEST.json").read_text())
    assert man["rc1_source_commit"] == ev["source"]["commit"]
    assert man["image_sha256_expected"] == ev["image"]["sha256"] and man["image_bytes"] == ev["image"]["bytes"]
    assert man["image_included"] is False and man["flashing_tool_included"] is False and man["public_release"] is False
    assert man["rehearsal_matrix"]["status"].startswith("historical")
    assert "matrix_source_commit" not in man and "image_sha256_recorded" not in man
    for f in ("firmware/FINAL_BUILD_EVIDENCE.json", "firmware/VERIFY_RC1_IMAGE.bat", "build-kit/build_rc1.sh",
              "build-kit/README_BUILD_RC1_HE.md", "build-kit/FINAL_BUILD_EVIDENCE.json",
              "reports/PREVIEW_RC1_DASHBOARD.html", "screenshots/index.html", "validation/validation_form.html",
              "diagnostics/device-diagnostics/devdiag.py"):
        assert (pkg / f).is_file(), f
    assert (pkg / "firmware/FINAL_BUILD_EVIDENCE.json").read_bytes() == EVIDENCE[-1].read_bytes()
    assert not list(pkg.rglob("*.bin"))
    for line in (pkg / "SHA256SUMS.txt").read_text().splitlines():
        h, name = line.split("  ", 1)
        assert hashlib.sha256((pkg / name).read_bytes()).hexdigest() == h, name


def test_package_refuses_an_image_that_does_not_match(tmp_path):
    ev = _ev()
    fake = tmp_path / "img.bin"
    fake.write_bytes(b"\0" * ev["image"]["bytes"])          # right size, wrong content
    r = _package(tmp_path / "out", "--image", str(fake))
    assert r.returncode != 0 and "does not match the final-build evidence" in (r.stdout + r.stderr)
    assert not (tmp_path / "out/M17Link-Preview-1-RC1").exists()


def test_package_accepts_an_image_that_matches_a_given_evidence(tmp_path):
    """the check is the evidence's hash and size, whatever the evidence: a synthetic evidence for a synthetic image"""
    img = tmp_path / "synthetic.bin"
    img.write_bytes(b"SYNTHETIC M17Link test image, not firmware\n")
    ev = _ev()
    ev["image"] = dict(ev["image"], sha256=hashlib.sha256(img.read_bytes()).hexdigest(), bytes=img.stat().st_size)
    evp = tmp_path / "ev.json"
    evp.write_text(json.dumps(ev))
    r = _package(tmp_path / "out", "--evidence", str(evp), "--image", str(img))
    assert r.returncode == 0, r.stderr
    pkg = tmp_path / "out/M17Link-Preview-1-RC1"
    man = json.loads((pkg / "BUILD_MANIFEST.json").read_text())
    assert man["image_included"] and man["image_matches_evidence"]
    assert (pkg / "firmware" / ev["image"]["file_name"]).read_bytes() == img.read_bytes()
