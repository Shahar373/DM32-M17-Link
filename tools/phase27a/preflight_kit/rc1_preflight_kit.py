#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""M17Link Preview 1 RC1: offline preflight kit runner (Windows or Linux, Python 3.8+, standard library only).

It reads files and writes reports and, for 'merge', one merged image on this PC. It never opens a serial port,
never talks to a radio, never flashes and never transmits. There is no command that installs anything.

    py -3 rc1_preflight_kit.py verify
    py -3 rc1_preflight_kit.py app      [--image RC1.bin]
    py -3 rc1_preflight_kit.py merge    [--image RC1.bin] [--stock STOCK.bin] [--out MERGED.bin]
    py -3 rc1_preflight_kit.py merged   [--image RC1.bin] --merged MERGED.bin [--backup DIR] [--stock FILE] [--trunking-kit DIR]
    py -3 rc1_preflight_kit.py readback [--image RC1.bin] --merged MERGED.bin --readback PROGMEM.bin [--backup DIR] ...

Two images, checked separately:
  app      the application-only image (M17Link-Preview-1-RC1-<commit12>.bin): its SHA-256 and size against the
           final-build evidence, then the unmodified M17Link preflight (--rxtx --release-only) on it with the map and
           flags of the same build. Result: APP PASS / APP FAIL. Not a hardware GO: backups and stock not read.
  merged   the image after the stock-codec merge (made on your PC from YOUR stock file): its first bytes must be the
           verified application image, then 0xFF up to the codec slot, then the slot; then the full preflight
           (backups, stock file, calibration, codec slot = NRF-049 code and tables). Result: GO / NO-GO.

The preflight's verdict is printed unchanged. Its one known FAIL for this Lean-based image is "required features
missing" (network services): it is accepted only when the list equals the pinned m17link-lean reference, exactly as
CI does (check_preview_preflight.py). Any other FAIL, or a required SKIP, is NO-GO.

Exit code: 0 PASS/GO, 1 FAIL/NO-GO, 2 usage or a missing file.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys

KIT = os.path.dirname(os.path.abspath(__file__))
EVIDENCE = os.path.join(KIT, "evidence", "FINAL_BUILD_EVIDENCE.json")
LEAN_REF = os.path.join(KIT, "reference", "pf-m17link-lean.json")
PREFLIGHT = os.path.join(KIT, "m17link", "tools", "preflight", "m17link_preflight.py")
CHECK_PREVIEW = os.path.join(KIT, "m17link", "tools", "phase27a", "check_preview_preflight.py")
CODEC_TOOL = os.path.join(KIT, "radiofoundry", "tools", "hrc7000_codec.py")
FW_FILES = ("rfoundry_dm32.map", "flags", "build_info", "version")
APP_BASE, CODEC_SLOT, PROGMEM = 0xC000, 0xE8000, 1 << 20
SLOT_OFF = CODEC_SLOT - APP_BASE          # 901,120: where the codec slot starts in a merged image
STOCK_NAME = "DM32_NRF_049_20251017.bin"
STOCK_SHA256 = "aff6b4dc09dcce45847173defba26e94157cc628af86826e21e5af227bdc52dd"
MISSING = "required features missing: "
EXCLUDED = ("work/", "SHA256SUMS.txt")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def say(status, text):
    print(f"  [{status:4}] {text}")


def die(text, code=2):
    print(f"\nSTOP: {text}")
    sys.exit(code)


# ---- the kit itself ---------------------------------------------------------------------------------
def verify_kit(quiet=False):
    """Every file in SHA256SUMS.txt is present and unchanged, and nothing else is in the kit (work/ aside)."""
    sums = os.path.join(KIT, "SHA256SUMS.txt")
    if not os.path.isfile(sums):
        die("SHA256SUMS.txt is missing: this is not a complete kit")
    listed = {}
    for line in open(sums, encoding="utf-8"):
        line = line.rstrip("\r\n")
        if line:
            h, name = line.split("  ", 1)
            listed[name] = h
    bad, missing = [], []
    for name, h in listed.items():
        p = os.path.join(KIT, *name.split("/"))
        if not os.path.isfile(p):
            missing.append(name)
        elif sha256_file(p) != h:
            bad.append(name)
    extra = []
    image_name = evidence()[1] if os.path.isfile(EVIDENCE) else None   # the owner's own copy, checked on its own
    for dp, dns, fns in os.walk(KIT):
        dns[:] = [d for d in dns if d not in ("__pycache__",)]
        for fn in fns:
            rel = os.path.relpath(os.path.join(dp, fn), KIT).replace(os.sep, "/")
            if rel in listed or rel.startswith(EXCLUDED) or rel == image_name:
                continue
            extra.append(rel)
    man = json.load(open(os.path.join(KIT, "KIT_MANIFEST.json"), encoding="utf-8"))
    man_bad = [f["path"] for f in man["files"] if listed.get(f["path"]) != f["sha256"]]
    ok = not (bad or missing or extra or man_bad)
    if not quiet or not ok:
        say("PASS" if not (bad or missing) else "FAIL",
            f"kit files: {len(listed)} listed, {len(missing)} missing, {len(bad)} changed"
            + (": " + ", ".join(missing + bad) if missing or bad else ""))
        say("PASS" if not extra else "FAIL", "no unlisted files in the kit" + (": " + ", ".join(extra) if extra else ""))
        say("PASS" if not man_bad else "FAIL", "KIT_MANIFEST.json agrees with SHA256SUMS.txt"
            + (": " + ", ".join(man_bad) if man_bad else ""))
        if man.get("label") == "SYNTHETIC":
            say("WARN", "this is a SYNTHETIC test kit: it is not evidence for the real RC1 image")
    return ok, man


def evidence():
    ev = json.load(open(EVIDENCE, encoding="utf-8"))
    return ev, ev["image"]["file_name"], ev["image"]["sha256"], ev["image"]["bytes"]


def find_image(given):
    ev, name, _, _ = evidence()
    c12 = ev["source"]["commit"][:12]
    if given:
        return given
    for d in (KIT, os.path.dirname(KIT), rf"C:\M17Link\RC1-{c12}", r"C:\M17Link\M17Link-Preview-1-RC1\firmware",
              os.path.join(os.path.expanduser("~"), "M17Link", f"RC1-{c12}")):
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    die(f"{name} not found; give its place with --image")


def check_app_image(path):
    """The application-only image against the final-build evidence. Returns its bytes."""
    ev, name, want, size = evidence()
    if not os.path.isfile(path):
        die(f"image not found: {path}")
    data = open(path, "rb").read()
    got = hashlib.sha256(data).hexdigest()
    say("INFO", f"image {path}: {len(data):,} bytes, SHA-256 {got}")
    ok = got == want and len(data) == size
    say("PASS" if got == want else "FAIL", f"SHA-256 equals the final-build evidence ({want[:16]}..., commit {ev['source']['commit'][:12]})")
    say("PASS" if len(data) == size else "FAIL", f"size {len(data):,} bytes (evidence: {size:,})")
    if not ok:
        print("\nRESULT: FAIL - this is not the verified RC1 application image. Nothing else was checked.")
        sys.exit(1)
    return data


def stage_firmware(data, work):
    """A firmware folder for the preflight: a byte copy of the verified image, plus the same build's map and flags."""
    fw = os.path.join(work, "firmware-rc1")
    os.makedirs(fw, exist_ok=True)
    with open(os.path.join(fw, "rfoundry_dm32.bin"), "wb") as f:
        f.write(data)
    for n in FW_FILES:
        shutil.copyfile(os.path.join(KIT, "firmware", n), os.path.join(fw, n))
    _, _, want, _ = evidence()
    if sha256_file(os.path.join(fw, "rfoundry_dm32.bin")) != want:
        die("the staged copy differs from the verified image")
    return fw


def run(args):
    # the child writes UTF-8 whatever the console code page, so a path with Hebrew letters cannot break it
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    p = subprocess.run([sys.executable, "-I"] + args, capture_output=True, env=env)
    return p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace")


def preflight(fw, work, extra, name):
    rep = os.path.join(work, f"{name}.json")
    rc, out = run([PREFLIGHT, "--rxtx", "--firmware", fw, "--json", rep] + extra)
    print("\n---- M17Link preflight output (unchanged) ----")
    print(out.rstrip())
    print("---- end of preflight output ----\n")
    if not os.path.isfile(rep):
        die("the preflight wrote no report")
    return rep, rc


def judge(rep, label_ok, label_bad, need_areas=()):
    """The preflight's own rule (a FAIL or a required SKIP is NO-GO), with the one CI exception: the network
    features Lean leaves out, accepted only when check_preview_preflight.py confirms the list equals Lean's."""
    items = json.load(open(rep, encoding="utf-8"))["items"]
    bad = [i for i in items if i["status"] == "FAIL" or (i["status"] == "SKIP" and i["required"])]
    allowed = [i for i in bad if i["area"] == "profile" and i["status"] == "FAIL" and i["check"].startswith(MISSING)]
    rc, out = run([CHECK_PREVIEW, LEAN_REF, rep])
    print("check_preview_preflight.py (the CI rule, against the pinned m17link-lean report):")
    print("  " + out.strip().replace("\n", "\n  "))
    others = [i for i in bad if i not in allowed[:1]]
    for i in others:
        say("FAIL", f"{i['area']}: {i['check']}")
    for area in need_areas:
        if not any(i["area"] == area and i["status"] == "PASS" for i in items):
            others.append({"area": area, "check": "no PASS line"})
            say("FAIL", f"{area}: the preflight reported no PASS here")
    ok = rc == 0 and len(allowed) == 1 and not others
    print(f"\nRESULT: {label_ok if ok else label_bad}")
    return 0 if ok else 1


def merged_layout(app, merged_path):
    """A merged image is the application, 0xFF up to the codec slot, then the slot (hrc7000_codec.merge)."""
    if not os.path.isfile(merged_path):
        die(f"merged image not found: {merged_path}")
    m = open(merged_path, "rb").read()
    say("INFO", f"merged image {merged_path}: {len(m):,} bytes, SHA-256 {hashlib.sha256(m).hexdigest()}")
    checks = [
        (m[:len(app)] == app, f"its first {len(app):,} bytes are the verified RC1 application image"),
        (len(m) > SLOT_OFF and m[len(app):SLOT_OFF] == b"\xff" * (SLOT_OFF - len(app)),
         f"0xFF padding from {len(app):,} up to the codec slot at +0x{SLOT_OFF:X} ({SLOT_OFF:,})"),
        (APP_BASE + len(m) <= PROGMEM, f"it ends inside program flash (0x{APP_BASE + len(m):06X} <= 0x100000)"),
    ]
    for ok, text in checks:
        say("PASS" if ok else "FAIL", text)
    say("INFO", f"codec slot part: {max(0, len(m) - SLOT_OFF):,} bytes (from your stock file; never share this file)")
    return all(ok for ok, _ in checks)


# ---- commands ---------------------------------------------------------------------------------------
def cmd_verify(a):
    print("Kit integrity (offline)\n")
    ok, man = verify_kit()
    print(f"\nRC1 source commit {man['rc1_source_commit']}, RadioFoundry {man['radiofoundry_commit']}")
    print("\nRESULT: " + ("KIT PASS" if ok else "KIT FAIL - do not use this kit"))
    return 0 if ok else 1


def common(a):
    ok, _ = verify_kit(quiet=True)
    if not ok:
        die("the kit failed its own integrity check (run 1_VERIFY_KIT.bat)", 1)
    say("PASS", "kit integrity (SHA256SUMS.txt)")
    work = a.work or os.path.join(KIT, "work")
    os.makedirs(work, exist_ok=True)
    return check_app_image(find_image(a.image)), work


def cmd_app(a):
    print("Stage A: the application-only RC1 image (offline; nothing is written to any radio)\n")
    data, work = common(a)
    fw = stage_firmware(data, work)
    rep, _ = preflight(fw, work, ["--release-only"], "pf-rc1-app")
    return judge(rep, "APP PASS - the application-only image, its map and flags pass every firmware and profile check"
                 " (this is not a hardware GO)", "APP FAIL - stop")


def cmd_merge(a):
    print("Codec merge on this PC (uses YOUR stock file; writes one file; touches no radio)\n")
    data, work = common(a)
    stock = a.stock or (rf"C:\dm32\stock\{STOCK_NAME}" if os.name == "nt" else None)
    if not stock or not os.path.isfile(stock):
        die(f"stock file not found: {stock} (give --stock)")
    got = sha256_file(stock)
    say("PASS" if got == STOCK_SHA256 else "FAIL", f"stock file SHA-256 {got[:16]}... (expected {STOCK_SHA256[:16]}...)")
    if got != STOCK_SHA256:
        die("this is not the DM32.NRF.01.049 file recorded for this radio", 1)
    out = a.out or os.path.join(os.path.expanduser("~"), "M17Link", "private",
                                os.path.splitext(evidence()[1])[0] + "_codec.bin")
    if os.path.abspath(out).startswith(KIT + os.sep):
        die("write the merged image outside the kit folder: it holds your stock codec and must never be shared")
    if os.path.exists(out):
        die(f"{out} exists; give another --out (nothing is overwritten)")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    fw = stage_firmware(data, work)
    rc, txt = run([CODEC_TOOL, "--board", "dm32", "--stock", stock, "--image", os.path.join(fw, "rfoundry_dm32.bin"),
                   "-o", out])
    print(txt.rstrip())
    if rc != 0 or not os.path.isfile(out):
        die("the codec tool did not write a merged image", 1)
    ok = merged_layout(data, out)
    print("\nRESULT: " + ("MERGE WRITTEN - now run 4_PREFLIGHT_MERGED.bat on it" if ok else "MERGE FAIL - do not use it"))
    return 0 if ok else 1


def full_args(a):
    x = []
    for opt, v in (("--backup", a.backup), ("--stock", a.stock), ("--trunking-kit", a.trunking_kit)):
        if v:
            x += [opt, v]
    return x


def cmd_merged(a):
    print("Stage B: the stock-codec merged image (offline; nothing is written to any radio)\n")
    data, work = common(a)
    ok = merged_layout(data, a.merged)
    fw = stage_firmware(data, work)
    rep, _ = preflight(fw, work, ["--merged", a.merged] + full_args(a), "pf-rc1-merged")
    r = judge(rep, "GO - for the owner's next gate only; this is not an install approval", "NO-GO - stop",
              need_areas=("codec", "backup", "stock", "calibration"))
    return r if ok else 1


def cmd_readback(a):
    print("After an install: compare a program-flash read with the merged image and the backup (files only)\n")
    data, work = common(a)
    ok = merged_layout(data, a.merged)
    fw = stage_firmware(data, work)
    rep, _ = preflight(fw, work, ["--merged", a.merged, "--readback", a.readback] + full_args(a), "pf-rc1-readback")
    r = judge(rep, "READBACK PASS - bootloader unchanged, program flash from 0xC000 equals the merged image",
              "READBACK FAIL - follow RECOVERY", need_areas=("readback", "codec"))
    return r if ok else 1


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):     # never stop on a character the console cannot show
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("verify")
    for name in ("app", "merge", "merged", "readback"):
        p = sub.add_parser(name)
        p.add_argument("--image", help="M17Link-Preview-1-RC1-<commit12>.bin (searched in the usual places if left out)")
        p.add_argument("--work", help="folder for the staged copy and the reports (default: <kit>/work)")
        if name == "merge":
            p.add_argument("--stock", help=rf"your {STOCK_NAME} (default C:\dm32\stock\...)")
            p.add_argument("--out", help=r"merged image to write (default %%USERPROFILE%%\M17Link\private\...)")
        if name in ("merged", "readback"):
            p.add_argument("--merged", required=True)
            p.add_argument("--backup")
            p.add_argument("--stock")
            p.add_argument("--trunking-kit")
        if name == "readback":
            p.add_argument("--readback", required=True)
    a = ap.parse_args(argv)
    return {"verify": cmd_verify, "app": cmd_app, "merge": cmd_merge, "merged": cmd_merged,
            "readback": cmd_readback}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
