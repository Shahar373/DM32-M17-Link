#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build M17Link-RC1-Offline-Preflight-Kit.zip: what the owner needs to run the offline preflight on Windows for
the frozen RC1 image without rebuilding it (the image itself is not in the kit).

    python tools/phase27a/make_preflight_kit.py \
        --preview-dir <work>/fw/pr/build/m17link-m17link-preview \
        --lean-dir    <work>/fw/pr/build/m17link-m17link-lean \
        --rf-repo     <work>/fw/pr  --out build/M17Link-RC1-Offline-Preflight-Kit.zip

It refuses to write a kit unless:
  - the image in --preview-dir has the SHA-256 and size of the final-build evidence, and the build's version file
    carries the evidence's build identity (RadioFoundry pin and the source commit's time);
  - the map in that same folder describes an image of exactly that size (__image_end);
  - the Lean build in --lean-dir has the same build identity, and its map agrees with its image;
  - the M17Link preflight and check_preview_preflight.py, taken from git at the RC1 source commit, pass the
    preview against the Lean report (the CI rule);
  - the RadioFoundry codec tool comes from git at the pin in firmware/upstream.lock of the source commit, and its
    own self-test passes;
  - the kit holds no firmware image and no codec bytes (no .bin, no .elf).
Images are never copied into the kit. Every file is listed with its source in KIT_MANIFEST.json.
"""
import argparse
import datetime
import glob
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys

for _s in (sys.stdout, sys.stderr):     # a path with Hebrew letters must not stop a cp1252 console
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(errors="backslashreplace")
import tempfile
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
KITSRC = os.path.join(REPO, "tools", "phase27a", "preflight_kit")
ROOT = "M17Link-RC1-Offline-Preflight-Kit"
APP_LOAD = 0x0300C000
FW_FILES = ("rfoundry_dm32.map", "flags", "build_info", "version")
# M17Link files the preflight needs, taken from git at the RC1 source commit (the same layout as the repository,
# so the preflight finds its documents and identity record without any change)
M17_FILES = ("tools/preflight/m17link_preflight.py", "tools/phase27a/check_preview_preflight.py",
             "docs/hardware/dm32_identity.json", "docs/hardware/RECOVERY.md",
             "docs/hardware/DM32_TRUNKING_KNOWLEDGE_TRANSFER.md", "docs/release/OPERATOR_VALIDATION.md",
             "docs/release/RXTX_OPERATOR_TEST_PLAN.md", "docs/phase27a/package/RECOVERY_HE.md", "LICENSE")
RF_PATHS = ("tools/hrc7000_codec.py", "tools/rfoundry/rfoundry", "LICENSE", "AUTHORS")
KIT_TOOLS = ("rc1_preflight_kit.py", "README_HE.md", "1_VERIFY_KIT.bat", "2_PREFLIGHT_APP_ONLY.bat",
             "3_MERGE_CODEC_ON_PC.bat", "4_PREFLIGHT_MERGED.bat", "5_CHECK_READBACK_FILE.bat")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def git(*a, cwd=REPO, binary=False):
    out = subprocess.run(["git", "-C", cwd] + list(a), capture_output=True, check=True).stdout
    return out if binary else out.decode().strip()


def fail(msg):
    sys.exit(f"make_preflight_kit: {msg}; no kit written")


def image_end(map_text):
    m = re.search(r"^\s+0x([0-9a-f]+)\s+__image_end = ", map_text, re.M)
    return int(m.group(1), 16) - APP_LOAD if m else None


def check_build(d, what, size=None, want_sha=None, ident=None):
    binp = os.path.join(d, "rfoundry_dm32.bin")
    for n in FW_FILES + ("rfoundry_dm32.bin",):
        if not os.path.isfile(os.path.join(d, n)):
            fail(f"{what}: {n} missing in {d}")
    img = open(binp, "rb").read()
    h = sha(img)
    if want_sha and (h != want_sha or len(img) != size):
        fail(f"{what}: image {h} / {len(img)} B is not the evidence's {want_sha} / {size} B")
    ver = open(os.path.join(d, "version"), encoding="utf-8").read().split()
    if ident and ver[:4] != ident:
        fail(f"{what}: build identity {ver[:4]} is not the evidence's {ident}")
    end = image_end(open(os.path.join(d, "rfoundry_dm32.map"), encoding="utf-8", errors="replace").read())
    if end != len(img):
        fail(f"{what}: the map's __image_end gives {end} B, the image is {len(img)} B: not the same build")
    return {"image_sha256": h, "image_bytes": len(img), "build_identity": " ".join(ver),
            "map_image_end_bytes": end}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ev_default = sorted(p for p in glob.glob(os.path.join(REPO, "docs/phase27a/data/final_build_*.json"))
                        if not p.endswith("_kit_check.json"))
    ap.add_argument("--evidence", default=ev_default[-1] if ev_default else None)
    ap.add_argument("--kit-check", help="the kit-build record (default: <evidence>_kit_check.json)")
    ap.add_argument("--preview-dir", required=True)
    ap.add_argument("--lean-dir", required=True)
    ap.add_argument("--rf-repo", required=True, help="a RadioFoundry git checkout that has the pinned commit")
    ap.add_argument("--lean-ci", help="optional: text naming an independent CI build of Lean at the same commit")
    ap.add_argument("--label", default="PRIVATE", choices=("PRIVATE", "SYNTHETIC"))
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    ev = json.load(open(a.evidence, encoding="utf-8"))
    src = ev["source"]["commit"]
    kit_check = a.kit_check or a.evidence[:-5] + "_kit_check.json"
    lock = git("show", f"{src}:firmware/upstream.lock")
    rf_pin = re.search(r"^RF_PR_SHA=([0-9a-f]{40})", lock, re.M).group(1)
    # The version file reads "<rf pin8>-dirty <RFOUNDRY_GIT_TIME> <BUILD_SOURCE> <BUILD_SOURCE_REPO>"
    bi = dict(kv.split("=", 1) for kv in ev["build"]["build_identity"].split())
    if bi["RFOUNDRY_GIT_TIME"] != str(ev["source"]["commit_time_unix"]):
        fail("the evidence's build identity does not carry its own commit time")
    ident = [rf_pin[:8] + "-dirty", bi["RFOUNDRY_GIT_TIME"], bi["BUILD_SOURCE"], bi["BUILD_SOURCE_REPO"]]
    pv = check_build(a.preview_dir, "preview", ev["image"]["bytes"], ev["image"]["sha256"], ident)
    ln = check_build(a.lean_dir, "lean", ident=ident)
    if subprocess.run(["git", "-C", a.rf_repo, "cat-file", "-e", rf_pin + "^{commit}"], capture_output=True).returncode:
        fail(f"{a.rf_repo} does not have the pinned RadioFoundry commit {rf_pin}")

    files = {}      # kit path -> (bytes, source dict)

    def add(path, data, source):
        files[path] = (data, source)

    ev_src = {"kind": "repository file", "repository": "Shahar373/DM32-M17-Link",
              "path": os.path.relpath(a.evidence, REPO).replace(os.sep, "/")}
    add("evidence/FINAL_BUILD_EVIDENCE.json", open(a.evidence, "rb").read(), ev_src)
    if os.path.isfile(kit_check):
        add("evidence/KIT_BUILD_CHECK.json", open(kit_check, "rb").read(),
            dict(ev_src, path=os.path.relpath(kit_check, REPO).replace(os.sep, "/")))
    for n in FW_FILES:
        add(f"firmware/{n}", open(os.path.join(a.preview_dir, n), "rb").read(),
            {"kind": "build output", "profile": "m17link-preview", "source_commit": src,
             "radiofoundry_commit": rf_pin, "same_folder_image_sha256": pv["image_sha256"],
             "same_folder_image_bytes": pv["image_bytes"], "build_identity": pv["build_identity"]})
        add(f"reference/lean/{n}", open(os.path.join(a.lean_dir, n), "rb").read(),
            {"kind": "build output", "profile": "m17link-lean", "source_commit": src, "radiofoundry_commit": rf_pin,
             "same_folder_image_sha256": ln["image_sha256"], "same_folder_image_bytes": ln["image_bytes"],
             "build_identity": ln["build_identity"]})
    for p in M17_FILES:
        add(f"m17link/{p}", git("show", f"{src}:{p}", binary=True),
            {"kind": "git", "repository": "Shahar373/DM32-M17-Link", "commit": src, "path": p})
    rf_tar = subprocess.run(["git", "-C", a.rf_repo, "archive", "--format=zip", rf_pin] + list(RF_PATHS),
                            capture_output=True, check=True).stdout
    with zipfile.ZipFile(io.BytesIO(rf_tar)) as z:
        for info in z.infolist():
            if not info.is_dir():
                add(f"radiofoundry/{info.filename}", z.read(info),
                    {"kind": "git", "repository": "RadioFoundry (PR 1593 head, pinned in firmware/upstream.lock)",
                     "commit": rf_pin, "path": info.filename})
    tools_commit = git("rev-parse", "HEAD")
    tools_dirty = bool(git("status", "--porcelain", "--", "tools/phase27a"))
    for n in KIT_TOOLS:
        add(n, open(os.path.join(KITSRC, n), "rb").read(),
            {"kind": "git", "repository": "Shahar373/DM32-M17-Link", "commit": tools_commit,
             "path": f"tools/phase27a/preflight_kit/{n}", "dirty": tools_dirty})

    with tempfile.TemporaryDirectory() as t:
        kit = os.path.join(t, ROOT)
        for p, (data, _) in files.items():
            dst = os.path.join(kit, *p.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "wb") as f:
                f.write(data)
        # The reference reports, made by the kit's own preflight (from git at the source commit), relative paths
        refs = {}
        for name, d in (("m17link-lean", a.lean_dir), ("m17link-preview", a.preview_dir)):
            stage = os.path.join(t, "stage", name)
            os.makedirs(stage)
            for n in FW_FILES + ("rfoundry_dm32.bin",):
                shutil.copyfile(os.path.join(d, n), os.path.join(stage, n))
            rep = os.path.join(t, f"pf-{name}.json")
            subprocess.run([sys.executable, "-I", os.path.join(kit, "m17link/tools/preflight/m17link_preflight.py"),
                            "--rxtx", "--release-only", "--firmware", os.path.join("stage", name), "--json", rep],
                           cwd=t, capture_output=True)
            refs[name] = rep
        chk = subprocess.run([sys.executable, "-I", os.path.join(kit, "m17link/tools/phase27a/check_preview_preflight.py"),
                              refs["m17link-lean"], refs["m17link-preview"]], capture_output=True, text=True)
        if chk.returncode:
            fail("the preview does not pass check_preview_preflight.py against Lean: " + chk.stdout + chk.stderr)
        selftest = subprocess.run([sys.executable, "-I", os.path.join(kit, "radiofoundry/tools/hrc7000_codec.py"),
                                   "--self-test"], capture_output=True, text=True)
        if selftest.returncode:
            fail("the pinned codec tool's self-test failed: " + selftest.stdout + selftest.stderr)
        made = {"kind": "generated by make_preflight_kit.py", "tool": "m17link/tools/preflight/m17link_preflight.py",
                "tool_commit": src, "args": "--rxtx --release-only", "tools_commit": tools_commit}
        add("reference/pf-m17link-lean.json", open(refs["m17link-lean"], "rb").read(),
            dict(made, input="reference/lean + its image " + ln["image_sha256"]))
        add("reference/pf-m17link-preview.json", open(refs["m17link-preview"], "rb").read(),
            dict(made, input="firmware/ + the RC1 image " + pv["image_sha256"]))
        lean_ref = {"profile": "m17link-lean", "source_commit": src, "radiofoundry_commit": rf_pin,
                    "image_sha256": ln["image_sha256"], "image_bytes": ln["image_bytes"],
                    "build_identity": ln["build_identity"], "independent_build": a.lean_ci or "none recorded",
                    "check_preview_preflight": chk.stdout.strip(), "image_included": False}
        add("evidence/LEAN_REFERENCE.json", (json.dumps(lean_ref, indent=1) + "\n").encode(), made)

    bins = [p for p in files if p.lower().endswith((".bin", ".elf", ".hex"))]
    if bins:
        fail("an image would go into the kit: " + ", ".join(bins))

    manifest = {
        "kit": ROOT, "label": a.label,
        "purpose": "offline preflight of the frozen M17Link Preview 1 RC1 image on Windows, without a rebuild",
        "rc1_source_commit": src, "rc1_commit_time_utc": ev["source"]["commit_time_utc"],
        "radiofoundry_commit": rf_pin,
        "rc1_image": {"file_name": ev["image"]["file_name"], "bytes": ev["image"]["bytes"],
                      "sha256": ev["image"]["sha256"], "included": False,
                      "map_image_end_bytes": pv["map_image_end_bytes"]},
        "lean_reference_image": {k: lean_ref[k] for k in ("image_sha256", "image_bytes", "independent_build")},
        "tools_commit": tools_commit, "tools_dirty": tools_dirty,
        "excluded": ["the RC1 image (the owner already holds it; c2fx licence: private evaluation only)",
                     "any stock firmware, codec bytes, backup, calibration or merged image",
                     "any flashing or serial tool"],
        "flashing_tool_included": False, "public_release": False,
        "written_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files": [{"path": p, "bytes": len(d), "sha256": sha(d), "source": s} for p, (d, s) in sorted(files.items())],
    }
    files["KIT_MANIFEST.json"] = ((json.dumps(manifest, indent=1, ensure_ascii=False) + "\n").encode(),
                                  {"kind": "generated"})
    sums = "".join(f"{sha(d)}  {p}\n" for p, (d, _) in sorted(files.items()))
    files["SHA256SUMS.txt"] = (sums.encode(), {"kind": "generated"})

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with zipfile.ZipFile(a.out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p, (d, _) in sorted(files.items()):
            zi = zipfile.ZipInfo(f"{ROOT}/{p}", date_time=(2026, 12, 16, 21, 58, 40))
            zi.external_attr = 0o644 << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, d)
    print(f"{a.out}: {len(files)} files, {os.path.getsize(a.out):,} bytes, SHA-256 {sha(open(a.out, 'rb').read())}")
    print(f"RC1 image {ev['image']['sha256']} (not included); map and flags of that build; Lean {ln['image_sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
