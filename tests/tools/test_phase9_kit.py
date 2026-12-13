# SPDX-License-Identifier: MIT
"""The Phase 9 Windows kit (tools/scripts/make_phase9_kit.sh, tools/windows/phase9): it carries no firmware image,
its scripts never flash, transmit or write, and its offline check passes on the assembled kit (SIMULATION only)."""
import json
import os
import pathlib
import re
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
WIN = ROOT / "tools/windows/phase9"
LIB = ROOT / "build/core/libm17link.so"
FORBIDDEN = re.compile(r"--write-app|--dangerous|stubtool|\bptt\b|\bflash\b.*--|QR_SET|quick_replies_set|\breset\b",
                       re.I)


def test_scripts_are_read_only():
    for f in sorted(WIN.glob("*.bat")):
        for line in f.read_text().splitlines():
            if line.lower().startswith("rem"):
                continue
            assert not FORBIDDEN.search(line), f"{f.name}: {line}"
            for py in re.findall(r"diagnostics\\(\w+\.py)", line):
                assert py in ("fw_identify.py", "hw_collect.py"), f"{f.name}: {py}"


@pytest.mark.skipif(not (ROOT / "firmware/_work/pr/tools/rfoundry_debug.py").exists(),
                    reason="no RadioFoundry tree (firmware/scripts/build_profiles.sh makes firmware/_work/pr)")
@pytest.mark.skipif(not LIB.exists(), reason="no build/core/libm17link.so (cmake -B build && cmake --build build)")
def test_kit_builds_and_checks_offline(tmp_path):
    log = tmp_path / "build.log"
    log.write_text("m17link-integration: sha256 " + "ab" * 32 + "  rfoundry_dm32.bin\n")
    subprocess.run(["sh", str(ROOT / "tools/scripts/make_phase9_kit.sh"), str(log)], check=True, capture_output=True)
    kit = ROOT / "build/phase9-kit"
    assert not list(kit.rglob("*.bin")) and not list(kit.rglob("*.hex"))
    man = json.loads((kit / "MANIFEST.json").read_text())
    assert man["firmware_images_included"] is False and man["profiles_expected"] == {"m17link-integration": "ab" * 32}
    assert len(man["overlays"]) == len(list((ROOT / "firmware/overlays").glob("*.patch")))
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", M17LINK_LIB=str(LIB))
    p = subprocess.run([sys.executable, str(kit / "windows/kit_check.py"), "--any-python", "--json",
                        str(tmp_path / "k.json")], capture_output=True, text=True, env=env, timeout=120)
    assert p.returncode == 0, p.stdout + p.stderr
    rep = json.loads((tmp_path / "k.json").read_text())
    assert rep["result"] == "PASS" and len(rep["checks"]) == 9 and rep["checks"][7]["check"] == "Studio"
    (kit / "windows/A_identify.bat").write_text("tampered")
    p = subprocess.run([sys.executable, str(kit / "windows/kit_check.py"), "--any-python"], capture_output=True,
                       text=True, env=env, timeout=120)
    assert p.returncode == 1 and "1 of" in p.stdout
