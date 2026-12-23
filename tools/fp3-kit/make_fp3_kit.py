#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Pack the FP3 kit. Offline. A real kit is private: it links c2fx and, in FP3, IMBE. Never publish it or put it in the repository.

    python tools/fp3-kit/make_fp3_kit.py --fixture --rf-repo RADIOFOUNDRY --out M17Link-FP3-FIXTURE-Kit.zip
    python tools/fp3-kit/make_fp3_kit.py --state
    python tools/fp3-kit/make_fp3_kit.py --source DIR --build1 DIR --build2 DIR --lean-dir DIR --stack1 FILE --build-log FILE
                                         --rf-repo DIR --toolchain TEXT --out OUT.zip

Three kinds, never mixed up:
  FIXTURE     made-up bytes in place of the firmware. For the tooling; its kit can never say GO
  UNVERIFIED  a real build of the commit in candidate.json, state BUILT. Its kit can never say GO on a radio's files
  APPROVED    the same with every line of 'verification' PASS and the operator's approval

This file holds the gates that are FP3's own: the candidate record, and that it is not an older image. The gates of the FP2.1 kit
(clean trees, two identical builds, feature flags and linker map, stack, RAM, preflight, one image, no codec) are its packer's,
used as it is: tools/fp2/make_lab_kit.py. That kit and its files are not changed.
"""
import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
CANDIDATE = os.path.join(HERE, "candidate.json")
DOCS = os.path.join(REPO, "docs", "fp3-kit")
DOC_FILES = ("INSTALL_HE.md", "ROLLBACK_HE.md", "ACCEPTANCE_WORKBOOK_HE.xlsx")
FIXTURE_PROFILE = "m17link-fp3-FIXTURE"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gen = _load(os.path.join(REPO, "tools", "fp2", "make_lab_kit.py"), "make_lab_kit")

# What FP3 adds to FP2.1, by the switches and functions of integration/fp3-hd-lab at 36e44c3. To be compared with the final commit.
FP3_FEATURES = {
    "HD LIVE (IMBE 4400) reception": ({"M17LINK_HD_RX": "1"}, ["m17hd_rx_unit", "m17hd_voice_block", "imbe_dec_frame"]),
    "HD DATA reception": ({"M17LINK_HD_DATA": "1"}, ["hdm_rx_frame", "hdm_object_ok", "m17hd_raw_next"]),
    "FP3 memory layout": ({"M17LINK_SMALL_LIBC": "1", "M17LINK_COLD_RAM": "1", "M17LINK_SHARED_POOL": "1"}, ["m17l_pool_claim"]),
}
FLASH_CHIPS = {     # the IDs that RadioFoundry's DM-32UV board file and hardware spec name
    "progmem": {"c84014": "1 MB GigaDevice, as in radio A"},
    "q128": {"852018": "16 MB Puya, as in radio A", "684018": "16 MB Boya, seen in a newer radio", "c84018": "16 MB GigaDevice", "ef4018": "16 MB Winbond"}}
STOCK = {
    "dm32-nrf-049": {"version": "DM32.NRF.01.049", "rf_section": "A", "state": "the version of radio A, which already runs FP2"},
    "dm32-nrfb-050": {"version": "DM32.NRFB.01.050", "rf_section": "B (expected)", "state":
                      "a newer radio with another RF section. RadioFoundry supports it, but M17Link was never tested on one: receive, transmit frequency and modem need their own plan"}}


def known_images():
    """older images, so that none can be packed or taken for FP3"""
    fp2 = gen.RELEASES["fp21"]["runner"]["previous"]
    fp21 = json.loads(gen.rd(REPO, "docs/field-preview-2.1/lab_kit_manifest.json"))["manifest"]["image"]
    rc1 = json.loads(gen.rd(REPO, "docs/phase27a/data/final_build_1579c0ed48ab.json"))["image"]
    return [{"name": n, "bytes": x["bytes"], "sha256": x["sha256"]} for n, x in (("Preview 1 RC1", rc1), ("FP2", fp2), ("FP2.1", fp21))]


def missing(c):
    """what candidate.json still lacks, as readable lines"""
    out = [f"{k} is not set" for k in ("source_branch", "source_commit", "profile", "image_sha256", "image_bytes") if not c.get(k)]
    if c.get("source_commit") and not re.fullmatch(r"[0-9a-f]{40}", c["source_commit"]):
        out.append("source_commit is not a full commit ID")
    out += [f"the commit of '{k}' that the candidate must contain is not set" for k, v in c["must_contain"].items() if not v]
    if c.get("profile") in {r["profile"] for r in gen.RELEASES.values()}:
        out.append(f"profile {c['profile']} is an older release's")
    if c.get("profile") and "lab" in c["profile"]:
        out.append(f"profile {c['profile']} is a laboratory image, not the release candidate")
    if c.get("image_sha256") in {x["sha256"] for x in known_images()}:
        out.append("image_sha256 is an older release's image")
    return out


def unapproved(c):
    out = [f"verification '{k}' has no PASS" for k, v in c["verification"].items() if v.get("result") != "PASS"]
    out += [f"verification '{k}' names no evidence" for k, v in c["verification"].items() if v.get("result") == "PASS" and not v.get("evidence")]
    return out + ([] if c.get("approved_by_operator") else ["approved_by_operator is not set"])


def gate(c):
    """'APPROVED' or 'UNVERIFIED', or stops"""
    if c.get("state") not in ("BUILT", "APPROVED"):
        gen.fail("candidate.json is " + str(c.get("state")) + ": there is no final FP3 firmware yet. Use --fixture for the tooling")
    bad = missing(c) + (unapproved(c) if c["state"] == "APPROVED" else [])
    if bad:
        gen.fail("candidate.json: " + "; ".join(bad))
    return "APPROVED" if c["state"] == "APPROVED" else "UNVERIFIED"


def contains(c, src):
    """the candidate's commit holds the final commits of every line of work: a build of one of them alone is not FP3"""
    for name, commit in c["must_contain"].items():
        if subprocess.run(["git", "-C", src, "merge-base", "--is-ancestor", commit, c["source_commit"]], capture_output=True).returncode:
            gen.fail(f"source_commit does not contain {name} ({commit}): not the combined firmware")


def release(kind, c):
    """FP3 as an entry of the FP2.1 packer's table"""
    fixture = kind == "FIXTURE"
    tag = {"FIXTURE": "-FIXTURE", "UNVERIFIED": "-UNVERIFIED", "APPROVED": ""}[kind]
    old = gen.RELEASES["fp21"]["runner"]
    accept = c["install_on_stock"]
    runner = {
        "short": "FP3" + tag, "tag": "fp3", "image": f"M17Link-FP3{tag}-APP-ONLY.bin", "merged": f"M17Link-FP3{tag}-MERGED-RADIO-{{radio}}.bin",
        "radios": {"A": {"what": "the handheld that holds FP2", "root": "C:\\dm32", "previous": True}, "B": {"what": "the new DM-32UV", "root": "C:\\dm32-b"}},
        "previous": old["previous"], "install_tools": old["install_tools"], "flash_chips": FLASH_CHIPS,
        "stock_versions": {k: dict(v, install=k in accept) for k, v in STOCK.items()}, "known_images": known_images(),
        "candidate": {"state": kind, "verification": {} if fixture else c["verification"], "approved_by_operator": None if fixture else c["approved_by_operator"]},
        "kit_commit": gen.git("log", "-1", "--format=%H", "--", "tools/fp3-kit", "docs/fp3-kit") or "not committed"}
    return dict(gen.RELEASES["fp21"], name=f"M17Link Field Preview 3 RC1 ({kind})", branch="none: made-up bytes" if fixture else c["source_branch"],
                root=f"M17Link-FP3{tag}-Kit", image=runner["image"], profile=FIXTURE_PROFILE if fixture else c["profile"],
                docs=DOCS, doc_files=DOC_FILES, extra=None, source_commit=None if fixture else c["source_commit"], runner=runner,
                features=dict(gen.RELEASES["fp21"]["features"], **FP3_FEATURES),
                must_provide=["for each radio its own folder: backup (read1, read2), DM32-Trunking at 1d2c4734, RadioFoundry at a8941a69, RadioFoundry-m17 at 56417e3e",
                              "radio A also: stock\\DM32_NRF_049_20251017.bin and m17link\\M17Link-FP2_codec.bin, the image it holds now"])


def staging(t):
    """the kit's own files: FP2's runner unchanged, FP3's runner and its launchers"""
    d = os.path.join(t, "files")
    os.makedirs(os.path.join(d, "fp3"))
    shutil.copyfile(os.path.join(REPO, "tools", "fp2", "kit", "fp2_kit.py"), os.path.join(d, "fp2_kit.py"))
    for n in ("fp3_kit.py", "FP3.ps1", "FP3.bat"):
        shutil.copyfile(os.path.join(HERE, "kit", n), os.path.join(d, "fp3", n))
    return d


def pack(kind, c, args):
    """the FP2.1 packer with FP3's entry and files; its table and folder are put back afterwards"""
    folder = gen.KITSRC
    with tempfile.TemporaryDirectory() as t:
        gen.KITSRC, gen.RELEASES["fp3"] = staging(t), dict(release(kind, c), extra="fp3")
        try:
            return gen.main(["--release", "fp3", "--label", "SYNTHETIC" if kind == "FIXTURE" else "PRIVATE"] + args)
        finally:
            gen.KITSRC = folder
            del gen.RELEASES["fp3"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--state", action="store_true", help="what the candidate still lacks")
    ap.add_argument("--fixture", action="store_true")
    ap.add_argument("--candidate", default=CANDIDATE, help=argparse.SUPPRESS)
    ap.add_argument("--rf-repo")
    ap.add_argument("--out")
    a, rest = ap.parse_known_args(argv)
    with open(a.candidate, encoding="utf-8") as f:
        c = json.load(f)
    if a.state:
        todo = missing(c) + unapproved(c)
        print(f"candidate.json: {c['state']}" + "".join("\n  - " + x for x in todo))
        return 1 if todo or c["state"] != "APPROVED" else 0
    if not a.rf_repo or not a.out:
        ap.error("--rf-repo and --out are required")
    common = ["--rf-repo", a.rf_repo, "--out", a.out]
    if a.fixture:
        if rest:
            ap.error("a fixture takes no build")
        fixture = _load(os.path.join(HERE, "fixture.py"), "fp3_fixture")
        with tempfile.TemporaryDirectory() as t:
            return pack("FIXTURE", c, common + fixture.build(t, release("FIXTURE", c), gen))
    kind = gate(c)
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--source", required=True)
    pre.add_argument("--build1", required=True)
    b, _ = pre.parse_known_args(rest)
    contains(c, b.source)
    img = gen.rd(b.build1, "rfoundry_dm32.bin")
    if gen.sha(img) != c["image_sha256"] or len(img) != c["image_bytes"]:
        gen.fail(f"the build ({gen.sha(img)}, {len(img)} bytes) is not the image in candidate.json")
    if b"SYNTHETIC" in img[:64]:
        gen.fail("the build is a fixture")
    return pack(kind, c, common + rest)


if __name__ == "__main__":
    sys.exit(main())
