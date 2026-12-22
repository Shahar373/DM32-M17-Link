#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build M17Link-FP2-Lab-Kit.zip or M17Link-FP2.1-Lab-Kit.zip from two finished builds of one commit. Offline; private (the image links c2fx, whose
table licence is open: never publish the zip or put it in the repository).

    python tools/fp2/make_lab_kit.py --build1 DIR --build2 DIR --lean-dir DIR --stack1 FILE --build-log FILE --rf-repo DIR --out OUT.zip [--release fp21 --source DIR]

FP2.1: tools/fp21/make_kit.sh does all of it. --source is a clean checkout of the approved firmware commit; the kit's runner
and documents come from this repository, whose commit the manifest names separately.

It writes nothing unless:
  - this repository and the source are clean, and the source is at the commit whose time is in the builds' version files
    (FP2.1: at the one approved commit);
  - both builds of the release's profile are byte-identical, and each map ends where its image ends;
  - the effective compiler flags have every FP2 capability on and the experimental DATA ONLY receiver off, and the
    linker map agrees;
  - the stack gate passes; the preflight's report misses exactly what the m17link-lean reference misses;
  - the pinned codec tool passes its self-test;
  - the only image in the kit is the application-only one, and it ends below the codec slot.
"""
import argparse
import datetime
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
KITSRC = os.path.join(REPO, "tools", "fp2", "kit")
DOCS = os.path.join(REPO, "docs", "field-preview-2")
ROOT, IMAGE, PROFILE = "M17Link-FP2-Lab-Kit", "M17Link-FP2.bin", "m17link-preview-rc2-fp2"
APP_LOAD, APP_BASE, CODEC_SLOT, RAM_TOTAL = 0x0300C000, 0xC000, 0xE8000, 211456
FW_FILES = ("rfoundry_dm32.map", "flags", "build_info", "version")
DOC_FILES = ("INSTALL_HE.md", "ROLLBACK_HE.md", "ACCEPTANCE_HE.md", "KNOWN_ISSUES.md", "RELEASE_NOTES_HE.md")
M17_FILES = ("tools/preflight/m17link_preflight.py", "tools/phase27a/check_preview_preflight.py", "docs/hardware/dm32_identity.json",
             "docs/hardware/RECOVERY.md", "docs/hardware/DM32_TRUNKING_KNOWLEDGE_TRANSFER.md", "docs/release/OPERATOR_VALIDATION.md",
             "docs/release/RXTX_OPERATOR_TEST_PLAN.md", "LICENSE")
RF_PATHS = ("tools/hrc7000_codec.py", "tools/rfoundry/rfoundry", "LICENSE", "AUTHORS")
# capability: (effective flags that must have this value, functions that must be in the linker map)
FEATURES = {
    "boot logo (Shahar)": ({"M17LINK_SPLASH": "1", "M17LINK_SPLASH_LOGO": "84"}, ["m17l_splash_draw"]),
    "boot melody D": ({"M17LINK_STARTUP_TONE": "1"}, []),
    "RC2 handheld UI": ({"M17LINK_RC21": "1", "M17LINK_HOME": "6", "M17LINK_MSG_V2": "1", "M17LINK_MENU": "1"}, []),
    "Hebrew UI and messages": ({"M17LINK_HEBREW": "1", "M17LINK_INPUT": "1"}, ["m17h_disp_has_rtl"]),
    "M17 voice": ({"M17_VOICE": "1", "M17LINK_C2_1600": "1"}, ["m17VoiceStreaming"]),
    "M17 text": ({"M17_PACKET": "1", "M17LINK_APPS": "1"}, ["m17l_msgr_init"]),
    "reliable messaging and ACK": ({"M17LINK_RELIABLE": "1"}, []),
    "device roles": ({"M17LINK_ROLE": "1"}, ["m17l_role_set"]),
    "GPS and directed D1": ({"GPS": "1", "M17LINK_RC23": "1", "M17LINK_RC23_TX": "1"}, ["m17l_d1_encode", "m17l_rtx_step"]),
    "DT1": ({"M17LINK_RC23": "1"}, ["m17l_dt1_encode"]),
    "GWS1 reception": ({"M17LINK_RC23_GWS1": "1"}, ["m17l_gws1_decode"]),
    "Peer Information and Link Quality": ({"M17LINK_LINKQ": "1"}, []),
    "KISS and RX_META EXT_ID": ({"M17LINK_KISS": "1", "M17LINK_GW_META": "1", "M17LINK_RX_EVENT": "1"}, []),
    "TX guard and TX inhibit": ({"M17LINK_TX_GUARD": "1"}, ["m17link_remote_tx_use", "key_tx"]),
}
ABSENT = {"experimental DATA ONLY (APL) receiver": ({"M17LINK_DATAONLY": "1"}, r"(aplm_\w+|do_accept)"),
          "RAM-stub entry from a running radio (--rfoundry-enter)": ({"STUB_ENTRY": "1"}, None),
          "raw air capture": ({"AIR_RAW": "1"}, None), "hotspot": ({"HOTSPOT": "1"}, None), "VOX": ({"VOX": "1"}, None),
          "band scope": ({"M17LINK_SCOPE": "1"}, None), "P25": ({"P25": "1"}, None), "NXDN": ({"NXDN": "1"}, None)}

FP21_FEATURES = {
    "channel and zone deletion with its guards": ({"M17LINK_FP21": "1"}, ["m17link_chg_delete", "m17link_chg_zone_delete", "m17link_chg_zone_remove"]),
    "kept preferences and role": ({"M17LINK_FP21": "1"}, ["m17l_set_encode", "m17l_set_decode", "m17l_prefs_poll", "m17r_svc_restore_role"]),
}
DEFAULTS = {"position_sharing": "Off after every start, RAM only", "battery_sharing": "Off after every start, RAM only",
            "automatic_receipts": "Off", "host_transmit": "not armed"}
RELEASES = {
    "fp2": {"name": "M17Link RC2 Field Preview 2", "branch": "integration/field-preview-2", "root": ROOT, "image": IMAGE, "profile": PROFILE,
            "docs": DOCS, "doc_files": DOC_FILES, "features": FEATURES, "defaults": DEFAULTS, "extra": None, "source_commit": None,
            "ram_budget": RAM_TOTAL, "runner": {}},
    "fp21": {"name": "M17Link Field Preview 2.1", "branch": "integration/field-preview-2.1", "root": "M17Link-FP2.1-Lab-Kit",
             "image": "M17Link-FP2.1.bin", "profile": "m17link-preview-rc2-fp21", "docs": os.path.join(REPO, "docs", "field-preview-2.1"),
             "doc_files": ("INSTALL_HE.md", "ROLLBACK_HE.md", "ACCEPTANCE_HE.md", "KNOWN_ISSUES.md"),
             "features": dict(FEATURES, **FP21_FEATURES), "extra": "fp21",
             "defaults": dict(DEFAULTS, kept_after_a_restart="device role, gateway callsign, report format, mode and intervals, message preferences"),
             "must_provide": ["DM32_NRF_049_20251017.bin", "for each radio its own backup folder (read1, read2, cal_page.bin, SHA256SUMS.txt)",
                              "for each radio its own app_from_dump.bin and PREP.txt", "radio A: M17Link-FP2_codec.bin, the merged image it holds now",
                              "DM32-Trunking checkout at 1d2c4734", "RadioFoundry checkouts (a8941a69 for the install, 56417e3e for rehearsal and diagnostics)"],
             "source_commit": "144fffbab745037a05c43aa58412c9f29445d090",         # approved by the operator, 2026-12-22
             "ram_budget": RAM_TOTAL * 85 // 100,                                  # the planning limit (docs/field-preview-2.1/FEATURE_MATRIX.md)
             "runner": {
                 "short": "FP2.1", "tag": "fp21", "image": "M17Link-FP2.1.bin",
                 "radios": {"A": {"what": "the handheld that holds FP2", "root": "C:\\dm32", "previous": "C:\\dm32\\m17link\\M17Link-FP2_codec.bin"},
                            "B": {"what": "the second DM-32UV", "root": "C:\\dm32-b"}},
                 # the image on radio A: FP2 at its own commit, built again twice with this result
                 "previous": {"name": "FP2", "commit": "4720bd3b682ed78da441f64ced8ab32f259117d0", "bytes": 753412,
                              "sha256": "c485a56363ced9d5322a00e30c9797e1295632d851570acdd8648fb730e0c34e"},
                 # the tools of the install command, as the rehearsal ran them; hashes with LF line ends
                 "install_tools": {"stubtool_commit": "a8941a69a2bf0f6846bae4a0739b6e55ff9772f4",
                                   "stubtool_sha256": "171f344a7d7ce517290506c7c52c16778b1050c6b269994c2f38582d6da047f7",
                                   "front_end_commit": "1d2c4734301b28ebf17802122175fc59b398f8a2",
                                   "front_end_sha256": "3c8ea7f630f830144a9bc588d94a7778b7c5bf8d78aba5e8738af607aa5aab6c"}}},
}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def rd(*p):
    with open(os.path.join(*p), "rb") as f:
        return f.read()


def git(*a, cwd=REPO, binary=False):
    out = subprocess.run(["git", "-C", cwd] + list(a), capture_output=True, check=True).stdout
    return out if binary else out.decode().strip()


def fail(msg):
    sys.exit(f"make_lab_kit: {msg}; no kit written")


def sym(m, name):
    r = re.search(r"^\s+0x([0-9a-f]+)\s+%s(?: = .*)?$" % re.escape(name), m, re.M)
    return int(r.group(1), 16) if r else None


def linked(m, pattern):
    live = m[m.index("Linker script and memory map"):]
    return re.search(r"^ \.text\.%s(\s|$)" % pattern, live, re.M) is not None


def effective(flags):
    return {k: v for k, v in re.findall(r"-DCONFIG_(\w+)=(\S+)", flags)}      # the last definition wins, as in the compiler


def check_build(d, ident):
    for n in FW_FILES + ("rfoundry_dm32.bin",):
        if not os.path.isfile(os.path.join(d, n)):
            fail(f"{n} missing in {d}")
    img, m = rd(d, "rfoundry_dm32.bin"), rd(d, "rfoundry_dm32.map").decode("utf-8", "replace")
    ver = rd(d, "version").decode().split()
    if ver[:4] != ident:
        fail(f"{d}: build identity {ver[:4]} is not {ident} (another commit)")
    if sym(m, "__image_end") != APP_LOAD + len(img):
        fail(f"{d}: the map's __image_end and the image size {len(img)} do not agree")
    if APP_BASE + len(img) > CODEC_SLOT:
        fail(f"{d}: the image reaches the codec slot")
    return img, m


def features(flags, m, table=None):
    eff, on, bad = effective(flags), {}, []
    for name, (want, syms) in (table or FEATURES).items():
        miss = [f"{k}={eff.get(k, 'undefined')}" for k, v in want.items() if eff.get(k) != v] + [s for s in syms if not linked(m, s)]
        on[name] = {"flags": {"CONFIG_" + k: eff.get(k) for k in want}, "linked": syms}
        bad += [f"{name}: {x}" for x in miss]
    for name, (off, pat) in ABSENT.items():
        bad += [f"{name}: {k} is on" for k, v in off.items() if eff.get(k) == v]
        if pat and linked(m, pat):
            bad.append(f"{name}: linked")
    if bad:
        fail("effective features are not the release's: " + "; ".join(bad))
    return on, eff


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for o in ("--build1", "--build2", "--lean-dir", "--stack1", "--build-log", "--rf-repo", "--out"):
        ap.add_argument(o, required=True)
    ap.add_argument("--toolchain", default="", help="the compiler's own version line")
    ap.add_argument("--label", default="PRIVATE", choices=("PRIVATE", "SYNTHETIC"))
    ap.add_argument("--release", default="fp2", choices=sorted(RELEASES))
    ap.add_argument("--source", default=REPO, help="checkout of the firmware's commit (default: this repository)")
    a = ap.parse_args(argv)
    rel, src = RELEASES[a.release], os.path.abspath(a.source)
    root, image, profile = rel["root"], rel["image"], rel["profile"]
    for tree in {REPO, src}:
        if os.path.realpath(a.out).startswith(os.path.realpath(tree) + os.sep) and \
                subprocess.run(["git", "-C", tree, "check-ignore", "-q", a.out]).returncode:
            fail("--out is inside the repository and not ignored")
        if a.label == "PRIVATE" and git("status", "--porcelain", cwd=tree):
            fail(f"{tree} has local changes")
    commit, ctime = git("rev-parse", "HEAD", cwd=src), git("log", "-1", "--format=%ct", cwd=src)
    if a.label == "PRIVATE" and rel["source_commit"] not in (None, commit):
        fail(f"--source is at {commit}, not at the approved commit {rel['source_commit']}")
    lock = dict(l.split("#")[0].strip().split("=", 1) for l in rd(src, "firmware/upstream.lock").decode().splitlines()
                if "=" in l and not l.startswith("#"))
    pin = lock["RF_PR_SHA"]
    ident = [pin[:8] + "-dirty", ctime, "fork", "Shahar373/DM32-M17-Link"]
    if os.path.realpath(a.build1) == os.path.realpath(a.build2):
        fail("--build1 and --build2 are the same folder")
    img, m = check_build(a.build1, ident)
    img2, _ = check_build(a.build2, ident)
    if img != img2:
        fail(f"the two builds differ: {sha(img)} / {sha(img2)}")
    lean, _ = check_build(a.lean_dir, ident)
    flags = rd(a.build1, "flags").decode()
    if f'M17LINK_PROFILE_NAME=\\"{profile}\\"' not in flags:
        fail(f"--build1 is not {profile}")
    feats, eff = features(flags, m, rel["features"])
    stack = rd(a.stack1).decode("utf-8", "replace")
    gate = subprocess.run([sys.executable, os.path.join(src, "tools/fwmatrix/stack_gate.py"), "--floors",
                           os.path.join(src, "firmware/stack_floors.json"), f"{profile}={a.stack1}"], capture_output=True, text=True)
    if gate.returncode:
        fail("stack gate: " + gate.stdout + gate.stderr)
    floors = json.loads(rd(src, "firmware/stack_floors.json"))["floors"][profile]
    tasks = {}
    for line in stack.splitlines():
        w = line.split()
        if w and w[0] in floors and len(w) >= 8 and w[7].lstrip("-").isdigit():
            tasks[w[0]] = {"free_bytes": int(w[7]), "floor_bytes": floors[w[0]], "margin_bytes": int(w[7]) - floors[w[0]]}

    files = {n: rd(KITSRC, n) for n in sorted(os.listdir(KITSRC)) if n.endswith((".py", ".bat"))}
    if rel["extra"]:
        files.update({n: rd(KITSRC, rel["extra"], n) for n in sorted(os.listdir(os.path.join(KITSRC, rel["extra"])))})
        files = {n: d.replace(b"M17Link FP2 offline kit", f"M17Link {rel['runner']['short']} offline kit".encode()) if n.endswith(".bat") else d
                 for n, d in files.items()}
    files.update({n: rd(rel["docs"], n) for n in rel["doc_files"]})
    files[image] = img
    files.update({f"firmware/{n}": rd(a.build1, n) for n in FW_FILES})
    files.update({f"m17link/{p}": git("show", f"{commit}:{p}", cwd=src, binary=True) for p in M17_FILES})
    rf = subprocess.run(["git", "-C", a.rf_repo, "archive", "--format=zip", pin] + list(RF_PATHS), capture_output=True, check=True).stdout
    with zipfile.ZipFile(io.BytesIO(rf)) as z:
        files.update({f"radiofoundry/{i.filename}": z.read(i) for i in z.infolist() if not i.is_dir()})
    stub = git("show", f"{pin}:stub/stubtool.py", cwd=a.rf_repo, binary=True)

    with tempfile.TemporaryDirectory() as t:
        kit = os.path.join(t, "kit")
        for p, d in files.items():
            dst = os.path.join(kit, *p.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "wb") as f:
                f.write(d)
        reps = {}
        for name, d in (("lean", a.lean_dir), ("release", a.build1)):
            os.makedirs(os.path.join(t, "stage", name))
            for n in FW_FILES + ("rfoundry_dm32.bin",):
                shutil.copyfile(os.path.join(d, n), os.path.join(t, "stage", name, n))
            reps[name] = os.path.join(t, name + ".json")
            subprocess.run([sys.executable, "-I", os.path.join(kit, "m17link/tools/preflight/m17link_preflight.py"), "--rxtx", "--release-only",
                            "--firmware", os.path.join("stage", name), "--json", reps[name]], cwd=t, capture_output=True)
        chk = subprocess.run([sys.executable, "-I", os.path.join(kit, "m17link/tools/phase27a/check_preview_preflight.py"), reps["lean"], reps["release"]],
                             capture_output=True, text=True)
        if chk.returncode:
            fail("the preflight reports more than the expected missing features: " + chk.stdout + chk.stderr)
        r = subprocess.run([sys.executable, "-I", os.path.join(kit, "radiofoundry/tools/hrc7000_codec.py"), "--self-test"], capture_output=True, text=True)
        if r.returncode:
            fail("the pinned codec tool's self-test failed: " + r.stdout + r.stderr)
        files["reference/pf-m17link-lean.json"] = rd(reps["lean"])

    bss_end = sym(m, "__bss_end")
    images = [p for p in files if p.lower().endswith((".bin", ".elf", ".hex"))]
    if images != [image]:
        fail(f"unexpected image files: {images}")
    size = re.search(r"RAM:\s+(\d+) B\s+(\d+) B", rd(a.build_log).decode("utf-8", "replace"))
    if not size or int(size.group(2)) != RAM_TOTAL:
        fail("--build-log has no RAM line of the linker")
    ram = int(size.group(1))
    if ram > rel["ram_budget"]:
        fail(f"static RAM {ram} is over the budget of {rel['ram_budget']}")
    man = {
        "kit": root, "label": a.label, "name": rel["name"], **({"release": rel["runner"]} if rel["runner"] else {}),
        "evidence": "BUILD; nothing was flashed or transmitted",
        "source": {"repository": "Shahar373/DM32-M17-Link", "branch": rel["branch"], "commit": commit, "commit_time_unix": int(ctime),
                   "commit_time_utc": datetime.datetime.fromtimestamp(int(ctime), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")},
        "packaging": {"commit": git("log", "-1", "--format=%H", "--", "tools/fp2", *(os.path.join(rel["docs"], n) for n in rel["doc_files"])),
                      "what": "the last change of the kit's runner and documents"},
        "radiofoundry": {"url": lock["RF_URL"], "pull_request": lock["RF_PR"], "commit": pin,
                         "overlays": sorted(n for n in os.listdir(os.path.join(src, "firmware/overlays")) if n.endswith(".patch"))},
        "toolchain": {"gcc": a.toolchain or lock["CSKY_GCC_VERSION"], "container_image": lock["CSKY_IMAGE"], "layer_sha256": lock["CSKY_LAYER_SHA256"]},
        "profile": profile, "build_identity": " ".join(ident), "reproducible": "two clean source trees, identical images",
        "image": {"file_name": image, "kind": "application only: no bootloader, no codec", "sha256": sha(img), "bytes": len(img),
                  "load_address": "0x%08X" % APP_LOAD, "end_address": "0x%08X" % (APP_LOAD + len(img)),
                  "flash_offset": "0x%06X-0x%06X" % (APP_BASE, APP_BASE + len(img))},
        "memory": {"flash_limit_bytes": CODEC_SLOT - APP_BASE, "flash_free_bytes": CODEC_SLOT - APP_BASE - len(img),
                   "ram_limit_bytes": RAM_TOTAL, "ram_budget_bytes": rel["ram_budget"], "ram_static_bytes": ram, "ram_free_bytes": RAM_TOTAL - ram,
                   "ram_bss_end": "0x%08X" % bss_end if bss_end else None},
        "stack": {"kind": "static analysis, not a measurement", "gate": "PASS", "tasks": tasks},
        "boundaries": {"bootloader": "0x000000-0x00BFFF, never written", "application": "0x00C000-0x0E7FFF", "codec_slot": "0x0E8000-0x0FFFFF, from the owner's stock file",
                       "expected_merged_bytes": 996868, "data_flash": "codeplug, and calibration at 0x0B3000: never written"},
        "features": feats, "intentionally_absent": sorted(ABSENT), "effective_config": dict(sorted(eff.items())),
        "defaults": rel["defaults"],
        "lean_reference": {"image_sha256": sha(lean), "check": chk.stdout.strip()}, "stubtool_sha256": sha(stub.replace(b"\r\n", b"\n")),
        "operator_must_provide": rel["must_provide"] if "must_provide" in rel else ["DM32_NRF_049_20251017.bin", "backup folder (read1, read2, cal_page.bin, SHA256SUMS.txt)", "app_from_dump.bin and PREP.txt",
                                  "DM32-Trunking checkout", "RadioFoundry checkouts (a8941a69 for the install, 56417e3e for rehearsal and diagnostics)"],
        "not_in_kit": ["stock firmware or codec bytes", "backups or calibration", "a merged image", "a flashing or serial tool"],
        "licence": "links c2fx (open table licence): private evaluation by the owner only, never redistribute", "public_release": False, "flashed": False,
        "files": [{"path": p, "bytes": len(d), "sha256": sha(d)} for p, d in sorted(files.items())]}
    files["BUILD_MANIFEST.json"] = (json.dumps(man, indent=1, ensure_ascii=False) + "\n").encode()
    files["SHA256SUMS.txt"] = "".join(f"{sha(d)}  {p}\n" for p, d in sorted(files.items())).encode()
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    when = datetime.datetime.fromtimestamp(int(ctime), datetime.timezone.utc).timetuple()[:6]
    with zipfile.ZipFile(a.out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p, d in sorted(files.items()):
            zi = zipfile.ZipInfo(f"{root}/{p}", date_time=when)
            zi.external_attr = 0o644 << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, d)
    print(f"{a.out}: {len(files)} files, {os.path.getsize(a.out):,} bytes, SHA-256 {sha(rd(a.out))}")
    print(f"{image}: {len(img):,} bytes, SHA-256 {sha(img)}, commit {commit}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
