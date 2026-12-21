#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""M17Link Field Preview 2 (FP2): offline preparation and verification (Windows or Linux, Python 3.8+, standard library).

It reads files and writes reports and image files on this PC. It never opens a serial port, never talks to a radio, never
flashes and never transmits. The kit has no flashing tool: 'ready' only prints the operator's own command.

    py -3 fp2_kit.py verify
    py -3 fp2_kit.py app
    py -3 fp2_kit.py merge    [--stock STOCK.bin] [--out MERGED.bin]
    py -3 fp2_kit.py merged   --merged MERGED.bin --trunking-kit DIR [--backup DIR] [--stock FILE]
    py -3 fp2_kit.py rollback [--backup DIR] [--restore app_from_dump.bin]
    py -3 fp2_kit.py rehearse --merged MERGED.bin [--upstream C:\\dm32\\RadioFoundry-m17] [--backup DIR]
    py -3 fp2_kit.py ready    --merged MERGED.bin --trunking-kit DIR [--port COMx] [...]
    py -3 fp2_kit.py readback --merged MERGED.bin --readback PROGMEM.bin --trunking-kit DIR [...]
    py -3 fp2_kit.py restored --readback PROGMEM.bin [--backup DIR]

Two images, never interchangeable:
  application-only  M17Link-FP2.bin, known by its SHA-256 in BUILD_MANIFEST.json. No codec; not what is written.
  merged            made on your PC from it and YOUR stock file. This is what is written. Private: never share it.

An unsupported feature is not a fault: this Lean-based image has no network services. The preflight's "required features
missing" line is accepted only when it names exactly what the pinned m17link-lean reference lacks. Any other FAIL, or a
required SKIP, is NO-GO.

Exit code: 0 PASS/GO, 1 FAIL/NO-GO, 2 usage or a missing file.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys

KIT = os.path.dirname(os.path.abspath(__file__))
WIN = os.name == "nt"
IMAGE = "M17Link-FP2.bin"
MANIFEST = "BUILD_MANIFEST.json"
SUMS = "SHA256SUMS.txt"
LEAN_REF = os.path.join(KIT, "reference", "pf-m17link-lean.json")
PREFLIGHT = os.path.join(KIT, "m17link", "tools", "preflight", "m17link_preflight.py")
CHECK_PREVIEW = os.path.join(KIT, "m17link", "tools", "phase27a", "check_preview_preflight.py")
CODEC_TOOL = os.path.join(KIT, "radiofoundry", "tools", "hrc7000_codec.py")
FW_FILES = ("rfoundry_dm32.map", "flags", "build_info", "version")
APP_BASE, CODEC_SLOT, PROGMEM, SECTOR = 0xC000, 0xE8000, 1 << 20, 4096
SLOT_OFF = CODEC_SLOT - APP_BASE            # 901,120: where the codec slot starts in a merged image
STOCK_NAME = "DM32_NRF_049_20251017.bin"
STOCK_SHA256 = "aff6b4dc09dcce45847173defba26e94157cc628af86826e21e5af227bdc52dd"
MISSING = "required features missing: "


def sha(b):
    return hashlib.sha256(b).hexdigest()


def read(path):
    with open(path, "rb") as f:
        return f.read()


def say(status, text):
    print(f"  [{status:4}] {text}")


def check(ok, text):
    say("PASS" if ok else "FAIL", text)
    return bool(ok)


def die(text, code=2):
    print(f"\nSTOP: {text}")
    sys.exit(code)


def need(path, what):
    if not path or not os.path.isfile(path):
        die(f"{what} not found: {path}")
    return path


def inside(path, folder):
    a, b = (os.path.normcase(os.path.realpath(p)) for p in (path, folder))
    return a == b or a.startswith(b + os.sep)


# ---- the kit itself ---------------------------------------------------------------------------------
def manifest():
    return json.load(open(os.path.join(KIT, MANIFEST), encoding="utf-8"))


def verify_kit(quiet=False):
    """Every file in SHA256SUMS.txt is there and unchanged, and nothing else is in the kit (work/ aside)."""
    path = os.path.join(KIT, SUMS)
    if not os.path.isfile(path):
        die(f"{SUMS} is missing: this is not a complete kit")
    listed = {}
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\r\n")
        if line:
            h, name = line.split("  ", 1)
            listed[name] = h
    missing = [n for n in listed if not os.path.isfile(os.path.join(KIT, *n.split("/")))]
    changed = [n for n, h in listed.items() if n not in missing and sha(read(os.path.join(KIT, *n.split("/")))) != h]
    extra = []
    for dp, dns, fns in os.walk(KIT):
        dns[:] = [d for d in dns if d != "__pycache__"]
        for fn in fns:
            rel = os.path.relpath(os.path.join(dp, fn), KIT).replace(os.sep, "/")
            if rel not in listed and rel != SUMS and not rel.startswith("work/"):
                extra.append(rel)
    must = [n for n in (IMAGE, MANIFEST, "fp2_kit.py") if n not in listed]
    ok = not (missing or changed or extra or must)
    if not ok or not quiet:
        check(not (missing or changed or must), f"kit files: {len(listed)} listed, {len(missing)} missing, {len(changed)} changed"
              + (": " + ", ".join(missing + changed + must) if missing or changed or must else ""))
        check(not extra, "no unlisted files in the kit" + (": " + ", ".join(extra) if extra else ""))
    man = manifest() if MANIFEST not in missing else {}
    if ok:
        img = read(os.path.join(KIT, IMAGE))
        ok = sha(img) == man["image"]["sha256"] and len(img) == man["image"]["bytes"]
        if not ok or not quiet:
            check(ok, f"{IMAGE} is the image {MANIFEST} names")
    if man.get("label") == "SYNTHETIC":
        say("WARN", "this is a SYNTHETIC test kit: it says nothing about the real FP2 image")
    return ok, man


def what_is(data, man):
    """A name for a file that is not the FP2 application image."""
    if not data:
        return "an empty file"
    if data[:9] == b"BFUV32-V2":
        return "a stock-format (vendor) file"
    if data[:man["image"]["bytes"]] == read(os.path.join(KIT, IMAGE)):
        return "a MERGED image (it holds a codec): give it with --merged" if len(data) > SLOT_OFF else "the FP2 image with bytes added"
    if len(data) == PROGMEM:
        return "a whole program-flash read"
    if data[:4] == b"\x80\xc0\x20\x70":
        return "another RadioFoundry image (RC1, Field Preview 1 or another build), or a damaged copy"
    return "not a firmware image this kit knows"


def app_image(man, given=None):
    path = given or os.path.join(KIT, IMAGE)
    data = read(need(path, "application image"))
    say("INFO", f"image {path}: {len(data):,} bytes, SHA-256 {sha(data)}")
    if not check(sha(data) == man["image"]["sha256"] and len(data) == man["image"]["bytes"],
                 f"it is the FP2 application-only image ({man['image']['sha256'][:16]}..., {man['image']['bytes']:,} bytes)"):
        print(f"\nRESULT: FAIL - this is {what_is(data, man)}, not {IMAGE}. Nothing else was checked.")
        sys.exit(1)
    check(APP_BASE + len(data) <= CODEC_SLOT, f"it ends at flash 0x{APP_BASE + len(data):06X}, below the codec slot 0x{CODEC_SLOT:06X}")
    return data


def stage(data, work):
    """A folder for the preflight: a copy of the verified image with the same build's map and flags."""
    fw = os.path.join(work, "firmware-fp2")
    os.makedirs(fw, exist_ok=True)
    with open(os.path.join(fw, "rfoundry_dm32.bin"), "wb") as f:
        f.write(data)
    for n in FW_FILES:
        shutil.copyfile(os.path.join(KIT, "firmware", n), os.path.join(fw, n))
    return fw


def run(args):
    # -X utf8: the child writes UTF-8 whatever the console code page, so a path with Hebrew letters cannot stop it. The
    # PYTHONIOENCODING variable would not do: -I ignores it
    p = subprocess.run([sys.executable, "-I", "-X", "utf8"] + args, capture_output=True)
    return p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace")


def preflight(fw, work, extra, name):
    rep = os.path.join(work, f"{name}.json")
    if os.path.exists(rep):
        os.remove(rep)                      # never judge an older run's report
    _, out = run([PREFLIGHT, "--rxtx", "--firmware", fw, "--json", rep] + extra)
    print("\n---- M17Link preflight output (unchanged) ----")
    print(out.rstrip())
    print("---- end of preflight output ----\n")
    if not os.path.isfile(rep):
        die("the preflight wrote no report")
    return rep


def judge(rep, man, need_areas=()):
    """The preflight's own rule (a FAIL or a required SKIP is NO-GO). One exception, the CI rule: the network features
    the image leaves out by design, and only when the list equals the m17link-lean reference's."""
    items = json.load(open(rep, encoding="utf-8"))["items"]
    bad = [i for i in items if i["status"] == "FAIL" or (i["status"] == "SKIP" and i["required"])]
    allowed = [i for i in bad if i["area"] == "profile" and i["status"] == "FAIL" and i["check"].startswith(MISSING)]
    rc, out = run([CHECK_PREVIEW, LEAN_REF, rep])
    if rc == 0 and len(allowed) == 1:
        say("INFO", "NOT SUPPORTED BY DESIGN (not a fault): " + allowed[0]["check"][len(MISSING):])
        for f in man.get("intentionally_absent", []):
            say("INFO", "NOT SUPPORTED BY DESIGN (not a fault): " + f)
    else:
        say("FAIL", "the missing-feature list is not the expected one: " + out.strip().replace("\n", " "))
    others = [i for i in bad if i not in allowed[:1]]
    for i in others:
        say("FAIL", f"GENUINE FAILURE, {i['area']}: {i['check']}" + (" (not checked)" if i["status"] == "SKIP" else ""))
    for area in need_areas:
        if not any(i["area"] == area and i["status"] == "PASS" for i in items):
            others.append(area)
            say("FAIL", f"{area}: the preflight reported no PASS here")
    return rc == 0 and len(allowed) == 1 and not others


def merged_layout(app, path):
    """The application, 0xFF up to the codec slot, then the slot (hrc7000_codec.merge). Returns (ok, bytes)."""
    m = read(need(path, "merged image"))
    say("INFO", f"merged image {path}: {len(m):,} bytes, SHA-256 {sha(m)}")
    ok = check(m[:len(app)] == app, f"its first {len(app):,} bytes are the FP2 application image")
    ok &= check(len(m) > SLOT_OFF, "it is a merged image, not an application-only one")
    ok &= check(m[len(app):SLOT_OFF] == b"\xff" * (SLOT_OFF - len(app)), f"0xFF from the application up to the codec slot at flash 0x{CODEC_SLOT:06X}")
    ok &= check(APP_BASE + len(m) <= PROGMEM, f"it ends inside program flash (0x{APP_BASE + len(m):06X} <= 0x{PROGMEM:06X})")
    return ok, m


# ---- the operator's files ---------------------------------------------------------------------------
def backup_dir(a):
    d = a.backup or (r"C:\dm32\backup" if WIN else None)
    if not d or not os.path.isdir(d):
        die(f"backup folder not found: {d} (give --backup)")
    return d


def backup_progmem(a):
    """The program flash of the backup: two identical reads, as SHA256SUMS.txt records them. Returns (ok, bytes)."""
    d = backup_dir(a)
    p1, p2 = (need(os.path.join(d, r, "progmem.bin"), "backup") for r in ("read1", "read2"))
    pm = read(p1)
    ok = check(len(pm) == PROGMEM, f"backup read1/progmem.bin: {len(pm):,} bytes")
    ok &= check(read(p2) == pm, "backup read1 and read2 of the program flash are identical")
    sums = read(need(os.path.join(d, "SHA256SUMS.txt"), "backup SHA256SUMS.txt")).decode("utf-8", "replace").lower()
    ok &= check(sha(pm) in sums, "backup SHA256SUMS.txt records this program flash")
    ok &= check(pm[APP_BASE:APP_BASE + 4] not in (b"\xff" * 4, b"\0" * 4), "the backup holds an application at 0xC000")
    return ok, pm


def restore_file(a, pm):
    """R1's file: the backup's own 0xC000..0x100000, as DM32-Trunking's kit prepared it (app_from_dump.bin)."""
    p = a.restore or (r"C:\dm32\fw\app_from_dump.bin" if WIN else None)
    if not p or not os.path.isfile(p):
        return check(False, f"restore file app_from_dump.bin not found: {p} (give --restore)")
    d = read(p)
    return check(d == pm[APP_BASE:APP_BASE + len(d)] and pm[APP_BASE + len(d):].strip(b"\xff") == b"" and len(d) > SECTOR,
                 f"{p} is this backup's own application area ({len(d):,} bytes)")


# ---- the simulated radio ----------------------------------------------------------------------------
def load_stubtool(a, man):
    root = a.upstream or (r"C:\dm32\RadioFoundry-m17" if WIN else None)
    p = os.path.join(root or "", "stub", "stubtool.py")
    need(p, "RadioFoundry's stubtool (give --upstream)")
    if not check(sha(read(p).replace(b"\r\n", b"\n")) == man["stubtool_sha256"],
                 f"{p} is the pinned revision {man['radiofoundry']['commit'][:8]}"):
        die("the rehearsal needs a RadioFoundry checkout at the pinned revision (C:\\dm32\\RadioFoundry-m17)", 1)
    spec = importlib.util.spec_from_file_location("fp2_stubtool", p)
    st = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(st)
    return st


class Interrupted(Exception):
    pass


def sim_write(st, flash, image, stop_after=None):
    """RadioFoundry's own write path against its simulated radio: boot ROM, stub load, dm32 profile, changed sectors,
    CRC read-back. Returns the flash afterwards, the sectors written and whether it finished."""
    univ = st.stub_univ_image()
    fake = st.FakeRadio(dict(flash), stub_len=(len(univ) + st.BLOCK - 1) // st.BLOCK * st.BLOCK)
    lay = st.univ_layout(univ)
    fake.univ = {"run": 0x30000, "end": lay[1], "board": 0, "flags": 0, "honor": True}
    fake.write_op = True
    r = st.Radio(fake, log=lambda *x: None)
    r.start(wait=2)
    r.configure("dm32")

    def progress(i, n):
        if stop_after is not None and i >= stop_after:
            raise Interrupted
    done = True
    try:
        # replace_stage: over stock firmware the owner's front end (dm32-stubtool.py) allows the first write
        r.write_image(image, progress=progress, replace_stage=True)
    except Interrupted:
        done = False
    return fake.images, sorted({w[2] for w in fake.writes if w[0] == "progmem"}), [w for w in fake.writes if w[0] != "progmem"], done


def rehearse(st, pm, merged, restore):
    """Install, an interrupted install with a resume, and a rollback, on a simulated radio holding this program flash."""
    end = APP_BASE + (len(merged) + SECTOR - 1) // SECTOR * SECTOR
    want = pm[:APP_BASE] + merged + b"\xff" * (end - APP_BASE - len(merged)) + pm[end:]
    data = bytes(range(256)) * 16 * 16      # a stand-in data flash: it must not change
    f0 = {"progmem": pm, "q128": data}
    f1, sec, other, done = sim_write(st, f0, merged)
    ok = check(done and f1["progmem"] == want, f"install: program flash equals the merged image, the rest is as before ({len(sec)} sectors written)")
    ok &= check(all(APP_BASE <= s < PROGMEM for s in sec) and f1["progmem"][:APP_BASE] == pm[:APP_BASE], "install: nothing below 0xC000 written, bootloader identical")
    ok &= check(not other and f1["q128"] == data, "install: data flash (codeplug, calibration) not written")
    f2, sec2, _, done2 = sim_write(st, f0, merged, stop_after=len(sec) // 2)
    ok &= check(not done2 and f2["progmem"] != want and f2["progmem"][:APP_BASE] == pm[:APP_BASE], f"interrupted install after {len(sec2)} sectors: bootloader identical")
    f3, sec3, _, done3 = sim_write(st, f2, merged)
    ok &= check(done3 and f3["progmem"] == want and len(sec3) < len(sec), f"the same command again finishes it ({len(sec3)} sectors)")
    _, sec4, _, done4 = sim_write(st, f1, merged)
    ok &= check(done4 and not sec4, "an install over itself writes nothing")
    for name, start in (("the installed image", f1), ("an interrupted install", f2)):
        f5, _, other5, done5 = sim_write(st, start, restore)
        ok &= check(done5 and f5["progmem"] == pm and not other5, f"rollback from {name}: the whole program flash equals the backup")
    return ok


# ---- commands ---------------------------------------------------------------------------------------
def common(a):
    ok, man = verify_kit(quiet=True)
    if not ok:
        die("the kit failed its own integrity check (run 1_VERIFY_KIT.bat)", 1)
    say("PASS", "kit integrity (SHA256SUMS.txt, BUILD_MANIFEST.json)")
    work = a.work or os.path.join(KIT, "work")
    os.makedirs(work, exist_ok=True)
    return man, app_image(man, getattr(a, "image", None)), work


def result(ok, good, bad):
    print(f"\nRESULT: {good if ok else bad}")
    return 0 if ok else 1


def cmd_verify(a):
    print("Kit integrity (offline)\n")
    ok, man = verify_kit()
    if man:
        print(f"\nFP2 source commit {man['source']['commit']}, RadioFoundry {man['radiofoundry']['commit']}")
    return result(ok, "KIT PASS", "KIT FAIL - do not use this kit")


def cmd_app(a):
    print("The application-only image (offline)\n")
    man, data, work = common(a)
    rep = preflight(stage(data, work), work, ["--release-only"], "pf-fp2-app")
    return result(judge(rep, man), "APP PASS - image, map and flags pass every firmware and profile check (this is not a hardware GO)",
                  "APP FAIL - stop")


def cmd_merge(a):
    print("Codec merge on this PC (uses YOUR stock file; writes one file)\n")
    man, data, work = common(a)
    stock = need(a.stock or (rf"C:\dm32\stock\{STOCK_NAME}" if WIN else None), "stock file (--stock)")
    if not check(sha(read(stock)) == STOCK_SHA256, f"stock file is {STOCK_NAME} (SHA-256 {STOCK_SHA256[:16]}...)"):
        die("this is not the DM32.NRF.01.049 file recorded for this radio; nothing was written", 1)
    out = a.out or os.path.join(os.path.expanduser("~"), "M17Link", "private", "M17Link-FP2_codec.bin")
    if inside(out, KIT):
        die("write the merged image outside the kit folder: it holds your stock codec and must never be shared")
    if os.path.exists(out):
        die(f"{out} exists; give another --out (nothing is overwritten)")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    rc, txt = run([CODEC_TOOL, "--board", "dm32", "--stock", stock, "--image", os.path.join(stage(data, work), "rfoundry_dm32.bin"), "-o", out])
    print(txt.rstrip())
    if rc != 0 or not os.path.isfile(out):
        die("the codec tool did not write a merged image", 1)
    ok, _ = merged_layout(data, out)
    return result(ok, f"MERGE WRITTEN - {out}", "MERGE FAIL - do not use the file")


def full_args(a, merged):
    x = ["--merged", merged]
    for opt, v in (("--backup", a.backup), ("--stock", a.stock), ("--trunking-kit", a.trunking_kit)):
        x += [opt, v] if v else []
    return x


def merged_ok(a, man, data, work, name="pf-fp2-merged", extra=(), areas=("codec", "backup", "stock", "calibration", "recovery")):
    ok, m = merged_layout(data, a.merged)
    rep = preflight(stage(data, work), work, full_args(a, a.merged) + list(extra), name)
    return judge(rep, man, areas) and ok, m


def cmd_merged(a):
    print("The merged image with your backups, stock file and calibration (offline)\n")
    man, data, work = common(a)
    ok, _ = merged_ok(a, man, data, work)
    return result(ok, "GO for the next preparation step (this is not an install approval)", "NO-GO - stop")


def cmd_rollback(a):
    print("Rollback prerequisites (offline)\n")
    ok, pm = backup_progmem(a)
    ok &= restore_file(a, pm)
    return result(ok, "ROLLBACK FILES PASS", "ROLLBACK FILES FAIL - do not install")


def rehearsal(a, man, m):
    ok, pm = backup_progmem(a)
    if not ok:
        return False
    st = load_stubtool(a, man)
    return rehearse(st, pm, m, pm[APP_BASE:])


def cmd_rehearse(a):
    print("Install and rollback on a SIMULATED radio holding your backup (no port is opened)\n")
    man, data, _ = common(a)
    ok, m = merged_layout(data, a.merged)
    ok = ok and rehearsal(a, man, m)
    return result(ok, "REHEARSAL PASS (SIMULATION; it says nothing about cable or radio)", "REHEARSAL FAIL - do not install")


def cmd_ready(a):
    print("Everything that can be checked before the supervised install (offline)\n")
    if a.port and not re.fullmatch(r"COM[0-9]{1,3}|/dev/tty[A-Za-z0-9]+", a.port):
        die("--port must look like COM4")
    man, data, work = common(a)
    ok, m = merged_ok(a, man, data, work)
    print("Rollback prerequisites:")
    rb, pm = backup_progmem(a)
    rb = restore_file(a, pm) and rb
    print("Rehearsal on a simulated radio:")
    rh = rehearsal(a, man, m)
    ok = ok and rb and rh
    if ok:
        port = a.port or "COMx"
        print("\nThe operator's own command, to run by hand after the approval in INSTALL_HE.md (this kit does not run it):\n"
              f"  py C:\\dm32\\DM32-Trunking\\tools\\dm32-stubtool.py --upstream C:\\dm32\\RadioFoundry {port} --board dm32 "
              f"--slow-cable --baud off --write-app \"{os.path.abspath(a.merged)}\"\n"
              f"  file SHA-256 {sha(m)}")
    return result(ok, "OFFLINE GO - files, codec, backup, rollback and rehearsal pass. The install itself needs the operator's approval",
                  "NO-GO - do not install")


def cmd_readback(a):
    print("After the install: your program-flash read against the merged image and the backup (files only)\n")
    man, data, work = common(a)
    need(a.readback, "read-back file")
    ok, _ = merged_ok(a, man, data, work, "pf-fp2-readback", ["--readback", a.readback], ("readback", "codec", "backup"))
    return result(ok, "READBACK PASS - bootloader unchanged, program flash from 0xC000 equals the merged image", "READBACK FAIL - follow ROLLBACK_HE.md")


def cmd_restored(a):
    print("After a rollback: your program-flash read against the backup (files only)\n")
    ok, pm = backup_progmem(a)
    rb = read(need(a.readback, "read-back file"))
    ok &= check(len(rb) == PROGMEM, f"read-back size {len(rb):,} bytes")
    same = rb == pm
    ok &= check(same, "the whole program flash equals the backup")
    if not same and len(rb) == PROGMEM:
        d = [s for s in range(0, PROGMEM, SECTOR) if rb[s:s + SECTOR] != pm[s:s + SECTOR]]
        say("INFO", f"{len(d)} sectors differ, the first at 0x{d[0]:06X}" + (" (BOOTLOADER: stop and ask)" if d[0] < APP_BASE else ""))
    return result(ok, "RESTORE PASS", "RESTORE FAIL - follow ROLLBACK_HE.md")


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):     # never stop on a character the console cannot show
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    cmds = {"verify": (cmd_verify, ""), "app": (cmd_app, "image work"), "merge": (cmd_merge, "image work stock out"),
            "merged": (cmd_merged, "image work stock MERGED backup trunking-kit"), "rollback": (cmd_rollback, "backup restore"),
            "rehearse": (cmd_rehearse, "image work MERGED backup upstream"),
            "ready": (cmd_ready, "image work stock MERGED backup trunking-kit restore upstream port"),
            "readback": (cmd_readback, "image work stock MERGED backup trunking-kit READBACK"),
            "restored": (cmd_restored, "backup READBACK")}
    helps = {"image": f"the application-only image (default: the kit's {IMAGE})", "work": "folder for reports (default: <kit>/work)",
             "stock": f"your {STOCK_NAME} (default C:\\dm32\\stock\\...)", "out": "merged image to write (default <home>/M17Link/private/M17Link-FP2_codec.bin)",
             "merged": "the merged image", "backup": "your backup folder (default C:\\dm32\\backup)",
             "trunking-kit": "DM32-Trunking folder (holds Restore-Dm32Stock.ps1 and dm32-stubtool.py)", "restore": "R1's file (default C:\\dm32\\fw\\app_from_dump.bin)",
             "upstream": "RadioFoundry checkout at the pinned revision (default C:\\dm32\\RadioFoundry-m17)", "port": "only printed in the command",
             "readback": "a 1 MB program-flash read"}
    for name, (fn, opts) in cmds.items():
        p = sub.add_parser(name)
        p.set_defaults(fn=fn)
        for o in opts.split():
            p.add_argument("--" + o.lower(), required=o.isupper(), help=helps[o.lower()])
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
