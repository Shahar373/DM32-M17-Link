# SPDX-License-Identifier: MIT
"""FP3 review: the FP3 installation kit (worktree kit) on made-up radios, through its own simulator. SIMULATION, SYNTHETIC firmware. No port, no radio.
What the kit's own tests already show (they were run and pass) is not repeated here."""
import importlib.util
import json
import os
import pathlib
import struct
import subprocess
import sys

import pytest

SLOT = 0xE8000 - 0xC000


@pytest.fixture(scope="module")
def base(tree, tmp_path_factory):
    """Both radios identified, B's image prepared; the kit then says that it is approved and that the radios are real, to see what it would tell an operator."""
    kit = tree("kit")
    rf = pathlib.Path(os.environ.get("FP3_RF", tree("base") / "firmware/_work/pr"))
    if subprocess.run(["git", "-C", rf, "cat-file", "-e", "a8941a69a2bf0f6846bae4a0739b6e55ff9772f4"], capture_output=True).returncode:
        pytest.skip("RadioFoundry a8941a69 is not here: git fetch it into FP3_RF")
    t = tmp_path_factory.mktemp("ערכה kit")
    r = subprocess.run([sys.executable, kit / "tools/fp3-kit/make_fp3_kit.py", "bidirectional", "--fixture", "--rf-repo", rf, "--out", t / "k.zip"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    spec = importlib.util.spec_from_file_location("fp3_simulate", kit / "tools/fp3-kit/simulate.py")
    sim = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sim)
    w = sim.World(t / "k.zip", t / "w", rf)
    for n in "AB":
        for what in ("read1", "read2"):
            assert w.read(n, what)[0] == 0
    for cmd, n in (("identify", "A"), ("identify", "B"), ("prepare", "B")):
        rc, out = w.run(cmd, n)
        assert rc == 0, out
    assert w.read("B", "now")[0] == 0
    man = w.kit / "BUILD_MANIFEST.json"
    m = json.loads(man.read_text(encoding="utf-8"))
    m["label"], m["release"]["candidate"] = "PRIVATE", {"state": "APPROVED", "verification": {"x": {"result": "PASS", "evidence": "x"}}}
    man.write_text(json.dumps(m), encoding="utf-8")
    p = w.kit / "RELEASE_MANIFEST.json"
    r = json.loads(p.read_text(encoding="utf-8"))
    r.update(state="APPROVED", gateway={"commit": "a" * 40}, firmware={"kind": "bidirectional", "commit": m["source"]["commit"], "image_sha256": m["image"]["sha256"]})
    r["host_interface"]["contract_revision"] = 3
    for f in r["findings"].values():
        f["closed_in"] = "b" * 40
    p.write_text(json.dumps(r), encoding="utf-8")
    w.seal()
    (w.root("B") / "SIMULATED_RADIO.txt").unlink()
    return w


@pytest.fixture
def w(base):
    """what a test changes in the small files of radio B is put back"""
    d = base.root("B")
    was = {p: p.read_bytes() for p in d.rglob("*") if p.is_file() and p.stat().st_size <= 1 << 20}
    yield base
    for p in d.rglob("*"):
        if p.is_file() and p.stat().st_size <= 1 << 20 and p not in was:
            p.unlink()
    for p, b in was.items():
        if not p.is_file() or p.read_bytes() != b:
            p.write_bytes(b)


def test_the_printed_command_names_the_tools_and_the_file_that_were_checked(w):
    """ST-05 of the FP2.1 kit is gone in this one."""
    rc, out = w.run("connected", "B", "--port", "COM4")
    assert rc == 0, out
    line = next(x for x in out.splitlines() if "--write-app" in x)
    assert all(str(p) in line for p in (w.root("B") / "DM32-Trunking/tools/dm32-stubtool.py", w.root("B") / "RadioFoundry", w.merged("B")))
    assert "CAN TRANSMIT" in out


@pytest.mark.parametrize("change", [lambda b: struct.pack_into("<I", b, SLOT + 32, struct.unpack_from("<I", b, SLOT + 32)[0] + 2), lambda b: b.extend(b"\x55" * 512),
                                    lambda b: b.__setitem__(100, b[100] ^ 1), lambda b: b.__delitem__(slice(SLOT + 40000, None))],
                         ids=["codec entry point", "bytes after the slot", "application", "cut short"])
def test_a_damaged_merged_image_is_refused(w, change):
    """ST-04 of the FP2.1 kit is gone in this one. Also with a matching record beside the file, so that it is the content that is judged."""
    import hashlib
    b, j = bytearray(w.merged("B").read_bytes()), w.merged("B").with_name(w.merged("B").name + ".json")
    change(b)
    w.merged("B").write_bytes(b)
    j.write_text(json.dumps(dict(json.loads(j.read_text(encoding="utf-8")), sha256=hashlib.sha256(b).hexdigest())), encoding="utf-8")
    rc, out = w.run("connected", "B", "--port", "COM4")
    assert rc != 0 and "--write-app" not in out, out[-1500:]


@pytest.mark.parametrize("name", ["tools/rfoundry/rfoundry/protect.py", "tools/rfoundry/rfoundry/boards.py", "boards/dm32/board.toml"])
def test_the_files_that_the_write_tool_loads_are_checked_too(w, name):
    """KIT-02. stubtool.py itself is pinned; it takes the protected flash regions and the radio's data from these files beside it."""
    p = w.root("B") / "RadioFoundry" / name
    p.write_bytes(p.read_bytes() + b"\n# not the pinned revision\n")
    rc, out = w.run("connected", "B", "--port", "COM4")
    assert rc != 0 and "--write-app" not in out


def test_a_repaired_build_of_the_same_kind_can_follow(w):
    """KIT-03. B holds the image of an earlier FP3 kit. A real kit has its commit in the image's name (a fixture kit has not: it gets one here);
    real_image.py prints the name that a real one gets."""
    man = w.kit / "BUILD_MANIFEST.json"
    was = man.read_bytes()
    m = json.loads(was)
    name = m["release"]["merged"]
    m["release"]["merged"] = name.replace("-MERGED", "-1234567-MERGED")
    assert m["release"]["merged"] != name and w.merged("B").is_file()
    man.write_text(json.dumps(m), encoding="utf-8")
    w.seal()
    try:
        rc, out = w.run("prepare", "B")
        assert rc == 0 and list(w.root("B").rglob("*-1234567-MERGED-RADIO-B.bin")), out[-1500:]
    finally:
        man.write_bytes(was)
        w.seal()


@pytest.mark.parametrize("finding", ["GW-13", "FW-09", "INT-03"])
def test_the_release_manifest_asks_for_every_p1_of_the_review(tree, finding):
    """KIT-01, for GW-13 and the two that the owner asked for. An APPROVED bidirectional kit can be packed while a P1 that the manifest does not list is open."""
    r = json.loads((tree("kit") / "tools/fp3-kit/release_manifest.json").read_text(encoding="utf-8"))
    assert finding in r["findings"]
