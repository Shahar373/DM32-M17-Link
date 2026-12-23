# SPDX-License-Identifier: MIT
"""The common release manifest: firmware, Gateway, host interface and kit are pinned together, and the Gateway is not asked to be in the firmware (HOST)."""
import json
import pathlib
import shutil
import subprocess
import zipfile

import pytest

import make_fp3_kit as mk
from test_packer import C, pinned

pins = mk.pins
CAPS = ("rx-only", "bidirectional")


def test_the_manifest_in_the_repository_is_honest():
    r = pins.load()
    assert r["integration"]["branch"] == "integration/field-preview-3" and {"FW-01", "FW-02", "GW-01", "HD-02", "CT-02", "GW-13", "FW-09", "INT-03", "INT-03-GW"} == set(r["findings"])
    assert not any("gateway" in C[cap]["must_contain"] for cap in CAPS)
    for cap in CAPS:
        if r["state"] == "PENDING":
            todo = pins.missing(r, cap)
            assert len(todo) > 5 and (cap == "rx-only") == (not [x for x in todo if x.startswith("FW-0")])
            with pytest.raises(SystemExit):
                mk.gate(C[cap], cap, r)


@pytest.mark.parametrize("path,value,text", [
    (("state",), "PENDING", "not PINNED"), (("integration", "branch"), "integration/fp3-hd-lab", "not integration/field-preview-3"), (("integration", "commit"), "abc", "integration.commit"),
    (("gateway", "commit"), None, "gateway.commit"), (("host_interface", "contract_revision"), None, "contract_revision"), (("kit", "content_sha256"), None, "kit.content_sha256"),
    (("host_interface", "hd_live_usb", "state"), "NOT DEFINED", "HD LIVE over USB"), (("host_interface", "hd_live_usb", "since_revision"), 4, "HD LIVE over USB"),
    (("findings", "FW-01", "closed_in"), None, "FW-01 is open"), (("findings", "FW-02", "evidence"), None, "FW-02 is said to be closed"), (("findings", "HD-02", "closed_in"), None, "HD-02 is open"), (("findings", "GW-13", "closed_in"), None, "GW-13 is open"),
    (("findings", "FW-09", "closed_in"), None, "FW-09 is open"), (("findings", "INT-03", "closed_in"), None, "INT-03 is open")])
def test_each_pin_is_needed(path, value, text):
    r = pinned()
    assert not pins.missing(r, "bidirectional") and not pins.missing(r, "rx-only")
    x = r
    for k in path[:-1]:
        x = x[k]
    x[path[-1]] = value
    assert text in "; ".join(pins.missing(r, "bidirectional"))


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    """A small repository: the integration line with the firmware, and a Gateway on a line of its own that never enters it."""
    d = tmp_path_factory.mktemp("repo")

    def git(*a):
        return subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.autocrlf=false", *a], check=True, capture_output=True, text=True).stdout.strip()

    def commit(files):
        for n, t in files.items():
            (d / n).parent.mkdir(parents=True, exist_ok=True)
            (d / n).write_text(t, encoding="utf-8", newline="\n")
        git("add", "-A")
        git("commit", "-qm", "x", "--allow-empty")
        return git("rev-parse", "HEAD")
    git("init", "-q")
    base = commit({"docs/fp3/HOST_CONTRACT.md": "**Contract revision 3, x**\n", "hddata/m17link_hd/rawif.py": "PORT, VERSION = 3, 1\n", "gateway/vgw/m17link_vgw/__init__.py": '__version__ = "0.2.0"\n'})
    fix = commit({"fw.c": "fixed\n"})
    fw = commit({"fw.c": "final\n"})
    top = commit({"notes": "later\n"})
    git("checkout", "-q", base)
    gw = commit({"gateway/vgw/app.py": "gateway\n"})
    old = commit({"hddata/m17link_hd/rawif.py": "PORT, VERSION = 3, 1\n# another\n"})
    r = pinned()
    r["integration"]["commit"], r["kit"]["content_sha256"] = top, pins.kit_revision()
    r["gateway"] = {"branch": "gw", "commit": gw, "version": "0.2.0"}
    r["host_interface"].update({k: v for k, v in pins.interface(d, fw).items()})
    for v in r["findings"].values():
        v["closed_in"] = fix if v["in"] == "firmware" else gw
    return d, r, {"source_commit": fw, "profile": "p", "image_sha256": "1" * 64, "image_bytes": 1, "approved_by_operator": None}, dict(base=base, fix=fix, fw=fw, top=top, gw=gw, old=old)


def test_a_gateway_beside_the_firmware_is_accepted(world):
    d, r, c, at = world
    assert not pins.holds(d, at["fw"], at["gw"]) and not pins.holds(d, at["top"], at["gw"]), "it is in neither"
    for cap in CAPS:
        assert pins.disagree(r, c, cap, d) == []


@pytest.mark.parametrize("path,value,text", [
    (("gateway", "commit"), "old", "carries another hddata/m17link_hd"), (("gateway", "commit"), "0" * 40, "is not in this clone"), (("gateway", "version"), "0.1.0", "gateway.version"),
    (("integration", "commit"), "fix", "is not on integration/field-preview-3"), (("host_interface", "contract_revision"), 2, "contract_revision is 2, the commit has 3"),
    (("host_interface", "contract_sha256"), "0" * 64, "contract_sha256"), (("host_interface", "hdraw_version"), 2, "hdraw_version"),
    (("findings", "FW-01", "closed_in"), "top", "FW-01 was closed in"), (("findings", "GW-01", "closed_in"), "old", "GW-01 was closed in"), (("kit", "content_sha256"), "0" * 64, "these kit files")])
def test_pins_that_do_not_belong_together(world, path, value, text):
    d, r, c, at = world
    r = json.loads(json.dumps(r))
    x = r
    for k in path[:-1]:
        x = x[k]
    x[path[-1]] = at.get(value, value)
    assert text in "; ".join(pins.disagree(r, c, "bidirectional", d))


def test_the_kit_revision_follows_the_files_and_not_the_line_ends(tmp_path):
    for x in pins.KIT_FILES:
        a, b = pathlib.Path(pins.REPO, x), tmp_path / x
        b.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(a, b, ignore=shutil.ignore_patterns("__pycache__")) if a.is_dir() else shutil.copy(a, b)
    was, p = pins.kit_revision(tmp_path), tmp_path / "docs/fp3-kit/INSTALL_HE.md"
    assert was == pins.kit_revision()
    t = p.read_bytes().replace(b"\r\n", b"\n")
    p.write_bytes(t.replace(b"\n", b"\r\n"))
    assert pins.kit_revision(tmp_path) == was
    p.write_bytes(t + b"x")
    assert pins.kit_revision(tmp_path) != was


def test_the_fixture_kit_says_what_is_not_pinned(trx_zip):
    r = json.loads(zipfile.ZipFile(trx_zip).read("M17Link-FP3-TRX-FIXTURE-Kit/RELEASE_MANIFEST.json"))
    assert r["state"] == "FIXTURE" and r["firmware"]["commit"] is None and r["firmware"]["kind"] == "bidirectional" and r["kit"]["content_sha256"] == pins.kit_revision()
    if pins.load()["state"] == "PENDING":
        assert r["gateway"]["commit"] is None and all(v["closed_in"] is None for v in r["findings"].values())
