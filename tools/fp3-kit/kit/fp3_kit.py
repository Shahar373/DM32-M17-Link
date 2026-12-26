#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""M17Link FP3 kit: identification, preparation and verification for two DM-32UV radios (Windows or Linux, Python 3.8 to 3.12+,
standard library). It is built on fp2_kit.py, the unchanged runner of the FP2 and FP2.1 kits, for the checks they share.

It has no serial code and no flashing tool. Two commands concern a radio:
  read       prints the operator's READ-ONLY command; with --run, and after a typed confirmation, starts the operator's own pinned tool
  connected  prints the install command, only for an approved candidate and a radio that passed everything. It never runs it

The three commands of INSTALL_HE.md run the single ones below in their order and stop at the first that does not pass:
  before      --radio B --port COMx   identify, prereq, prepare, ready, read now (the whole of both flashes), connected
  after       --radio B --port COMx   after the manual install: read after, readback
  rolledback  --radio B --port COMx   after a manual rollback: read restored, restored (--to, --file as below)

  verify                           the kit's own files, and what it holds: a fixture, an unverified build or an approved candidate
  app                              the application-only image
  classify  --file F               what a file is: application-only, merged, stock file, flash read, ... and whether it may be written
  gateway   --file RELEASE         is that Gateway the one that belongs to this firmware (RELEASE_MANIFEST.json)
  read      --radio B --what W --port COMx [--run] [--data-flash]        W: read1, read2, now, after, restored
  backup    --radio B [--copy DIR] the two reads are whole and are this radio's; with --copy, so is the second copy in another place
  identify  --radio B              the two reads, both flashes, chips, stock version, codec, calibration, and not the other radio's
  storage   --radio B              what the firmware will find in the data flash: blank, ours, foreign, unclear; whether a claim would be needed
  prereq    --radio B              is everything here that a supervised install needs before a firmware exists: backup, tools, stock file, ways back
  prepare   --radio B              the way back to stock, the codec from this radio's own flash, the list of protected files
  rehearse  --radio B              install, interruptions and rollback on a simulated radio with this radio's flash
  ready     --radio B              everything that files can show
  connected --radio B [--port COMx]   the radio on the cable, from the newest 'now' read
  readback  --radio B              after the install, from the newest 'after' read
  restored  --radio B [--to stock|previous]   after a rollback, from the newest 'restored' read

The radio backup kit (make_backup_kit.py) is the same runner without any firmware: verify, read, backup, identify, prereq, storage and classify only.

Each radio has one folder: A C:\\dm32, B C:\\dm32-b. Every file of a radio is under its folder, and nothing is ever overwritten.

Exit code: 0 pass, 1 fail / NO-GO / not installation-ready, 2 usage or a missing file.
"""
import argparse
import contextlib
import datetime
import glob
import importlib.util
import json
import os
import re
import subprocess
import sys
import time

KIT = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


f2 = _load(os.path.join(KIT, "fp2_kit.py"), "fp2_kit")
REL, say, check, die, need, read, sha = f2.REL, f2.say, f2.check, f2.die, f2.need, f2.read, f2.sha
f2.PREFLIGHT = os.path.join(KIT, "fp3_preflight.py")           # all of the preflight's checks, and the firmware kind this kit is meant to hold
APP_BASE, SLOT_OFF, PROGMEM, SECTOR = f2.APP_BASE, f2.SLOT_OFF, f2.PROGMEM, f2.SECTOR
DATAFLASH = 16 << 20
CAL_FIRST, CAL_END, CAL_ID = 0x1000, 0xC9000, 2             # RadioFoundry's rule (drivers/cal/baofeng): the page whose last byte is 2
CAL_HEADER = bytes.fromhex("00400047FFFFFFFF")
RF_WORD, VENDOR_WORD = bytes.fromhex("80c02070"), bytes.fromhex("2c1101c0")
BACKUP = ("read1/progmem.bin", "read1/q128.bin", "read2/progmem.bin", "read2/q128.bin", "cal_page.bin")
SIM_MARK = "SIMULATED_RADIO.txt"                            # written by simulate.py only: this folder is a made-up radio
MAX_AGE = 12 * 3600                                         # a read of the connected radio older than this says nothing about now
NO_FIRMWARE = ("verify", "classify", "read", "backup", "identify", "prereq", "storage")     # what the radio backup kit can do
SAFE_READ = {"--board", "--slow-cable", "--probe", "--progmem", "--q128", "--q128-range"}


# ---- what this kit may say ----------------------------------------------------------------------------
def approved(man):
    """an approved FP3 candidate: the packer writes this only for a build that passed every gate (candidate.json)"""
    c = REL.get("candidate") or {}
    v = c.get("verification") or {}
    return pinned_release(man) and man.get("label") == "PRIVATE" and c.get("state") == "APPROVED" and bool(v) and not c.get("undefined") and all(x.get("result") == "PASS" for x in v.values())


def pins():
    p = os.path.join(KIT, "RELEASE_MANIFEST.json")
    return json.loads(read(p).decode("utf-8")) if os.path.isfile(p) else {}


def pinned_release(man):
    """the common release manifest is complete, and is about the very image in this kit"""
    p = pins()
    fw, gw, host = (p.get(k) or {} for k in ("firmware", "gateway", "host_interface"))
    return bool(p.get("state") == "APPROVED" and fw.get("image_sha256") == man["image"]["sha256"] and fw.get("commit") == man["source"]["commit"] and fw.get("kind") == REL["firmware_kind"]
                and gw.get("commit") and host.get("contract_revision") and (not REL["can_transmit"] or host["hd_live_usb"]["state"] == "DEFINED") and all(x.get("closed_in") for x in p.get("findings", {}).values()))


def holds(man):
    if REL.get("backup_only"):
        return "NO firmware: it reads, backs up and identifies"
    if man.get("label") != "PRIVATE":
        return "a FIXTURE: made-up bytes, not firmware"
    return "an APPROVED candidate" if approved(man) else "an UNVERIFIED build: not approved for any radio"


def kind():
    if REL.get("backup_only"):
        return "nothing in it can be installed"
    return f"{REL['firmware_kind'].upper()} firmware ({REL['kind_title']})"


def finish(ok, r, man, good, bad):
    """The verdict. 'good' is used only for an approved candidate and a real radio's files."""
    if not ok:
        return f2.result(False, "", bad)
    if r and r.simulated:
        return f2.result(True, "SIMULATION PASS - a made-up radio. NOT INSTALLATION-READY", "")
    if not approved(man):
        return f2.result(False, "", "NOT INSTALLATION-READY - every file check passed, but this kit holds " + holds(man))
    return f2.result(True, good, "")


# ---- a radio and its folder ---------------------------------------------------------------------------
class Radio:
    def __init__(self, a, name=None, root=None):
        self.name = (name or a.radio or "").upper()
        known = REL["radios"]
        if self.name not in known:
            die("say which radio: " + ", ".join(f"--radio {k} ({v['what']})" for k, v in sorted(known.items())))
        self.what = known[self.name]["what"]
        self.root = os.path.abspath(root or known[self.name]["root"]) if root or f2.WIN else die("give --root and --other-root")
        self.simulated = os.path.isfile(os.path.join(self.root, SIM_MARK))
        # FP2 merged image on radio A, from the FP2 kit; the way back to it
        self.previous = self.p("m17link", "M17Link-FP2_codec.bin") if known[self.name].get("previous") else None

    def p(self, *parts):
        return os.path.join(self.root, *[x for q in parts for x in q.split("/")])

    @property
    def merged(self):
        return self.p("fp3", REL["merged"].replace("{radio}", self.name))

    @property
    def restore(self):
        return self.p("fw", "app_from_dump.bin")

    def ns(self, **more):
        """the arguments fp2_kit's functions take, all from this radio's folder"""
        d = dict(radio=self.name, backup=self.p("backup"), restore=self.restore, merged=None if REL.get("backup_only") else self.merged, stock=stock_file(self), previous=self.previous,
                 trunking_kit=self.p("DM32-Trunking"), upstream=self.p("RadioFoundry-m17"), install_upstream=self.p("RadioFoundry"))
        return argparse.Namespace(**dict(d, **more))


def radios(a):
    """(this radio, the other one). Two radios never share a folder."""
    r = Radio(a, root=a.root)
    o = Radio(a, next(k for k in REL["radios"] if k != r.name), a.other_root)
    say("INFO", f"radio {r.name} ({r.what}): {r.root}" + (" - SIMULATED" if r.simulated else ""))
    if f2.inside(r.root, o.root) or f2.inside(o.root, r.root):
        die("the two radios must have two separate folders", 1)
    return r, o


def new_file(path, data):
    """write once; an existing file is never replaced"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, "xb") as f:
            f.write(data)
    except FileExistsError:
        die(f"{path} exists; nothing is overwritten", 1)
    say("INFO", f"written: {path}")


def dump_json(d):
    return (json.dumps(d, indent=1, ensure_ascii=False) + "\n").encode("utf-8")


def stock_file(r):
    """the maker's file for this radio, if the owner put one in <root>\\stock (the same file for both, if both hold DM32.NRF.01.049)"""
    p = r.p("stock", f2.STOCK_NAME)
    if os.path.isfile(p):
        return p
    found = sorted(glob.glob(os.path.join(glob.escape(r.p("stock")), "*.bin")))
    return found[0] if len(found) == 1 else None


def codec_tool():
    return _load(f2.CODEC_TOOL, "hrc7000_codec")


# ---- identification: facts from the two reads, no assumption ------------------------------------------
def chips(folder):
    """the chip IDs that the read itself printed (--probe), from read.json"""
    p = os.path.join(folder, "read.json")
    if not os.path.isfile(p):
        return None, None
    rec = json.loads(read(p).decode("utf-8"))
    ids = {m: i for m, i in re.findall(r"^(progmem|q128)\s+JEDEC ([0-9a-f]{6})", rec.get("output", ""), re.M)}
    return rec, ids


def cal_pages(q):
    return [x for x in range(CAL_FIRST, CAL_END, SECTOR) if q[x + SECTOR - 1] == CAL_ID]


def blank(b):
    return not b.strip(b"\xff") or not b.strip(b"\0")


def two_reads(r):
    """Program and data flash of the backup: sizes, two equal reads that are two reads, not blank, not a mirrored smaller chip."""
    d = r.p("backup")
    paths = {n: need(os.path.join(d, *n.split("/")), "backup file") for n in BACKUP[:4]}
    data = {n: read(p) for n, p in paths.items()}
    ok, out = True, []
    for mem, size, what in (("progmem", PROGMEM, "program flash"), ("q128", DATAFLASH, "data flash")):
        a, b = data[f"read1/{mem}.bin"], data[f"read2/{mem}.bin"]
        ok &= check(len(a) == size and a == b, f"{what}: two reads of {len(a):,} and {len(b):,} bytes, " + ("identical" if a == b else "DIFFERENT"))
        same = os.path.samefile(paths[f"read1/{mem}.bin"], paths[f"read2/{mem}.bin"])
        ok &= check(not same, f"{what}: read1 and read2 are two files")
        ok &= check(len(a) == size and not blank(a) and a[:size // 2] != a[size // 2:], f"{what}: not blank and not a smaller chip read twice")
        out.append(a)
    r1, r2 = (chips(os.path.join(d, x))[0] for x in ("read1", "read2"))
    if r1 and r2:
        ok &= check(r1["finished"] <= r2["started"], "read2 was started after read1 had ended: two sessions with the radio")
    elif r.name == "A":
        say("INFO", "this backup was made before the FP3 kit: it has no reading log")
    else:
        ok &= check(False, "read1 and read2 each have a read.json (make both with 'read'; a copied file is not a second read)")
    return ok, out[0], out[1]


def sums(r, write):
    """SHA256SUMS.txt of the backup: the record of all five files. It is written once, by 'identify', and compared afterwards."""
    d, p = r.p("backup"), r.p("backup", "SHA256SUMS.txt")
    now = {n: sha(read(need(os.path.join(d, *n.split("/")), "backup file"))) for n in BACKUP}
    if not os.path.isfile(p):
        if not write:
            return check(False, "the backup has no SHA256SUMS.txt: run 'identify' first")
        new_file(p, "".join(f"{h}  {n}\n" for n, h in now.items()).encode("ascii"))
        return True
    listed = {}
    for line in read(p).decode("utf-8-sig", "replace").splitlines():
        m = re.match(r"\s*([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", line)
        if m:
            listed["/" + m.group(2).replace("\\", "/").lower()] = m.group(1).lower()
    bad = [n for n, h in now.items() if [v for k, v in listed.items() if k.endswith("/" + n)] != [h]]
    return check(not bad, "SHA256SUMS.txt matches all five backup files" if not bad else "SHA256SUMS.txt does not match: " + ", ".join(bad))


def whole_backup(r, o, write=False):
    """The backup itself: two equal reads, this radio's calibration page, and the record of all files. Nothing is said about whose
    firmware it is, so an unknown radio can be backed up as well. Returns (whole, program flash, data flash, page address)."""
    ok, pm, q = two_reads(r)
    if not ok:
        return False, pm, q, None
    # the calibration page first: it is what tells two radios apart
    pages = cal_pages(q)
    ok &= check(len(pages) == 1, "exactly one calibration page: " + (", ".join("0x%06X" % x for x in pages) or "none found"))
    if len(pages) != 1:
        return False, pm, q, None
    at = pages[0]
    page = q[at:at + SECTOR]
    ok &= check(page[:8] == CAL_HEADER, f"calibration page at 0x{at:06X} has the factory header")
    ok &= check(len(set(page[8:-1])) > 2, "calibration page holds data")
    cal_file = r.p("backup", "cal_page.bin")
    if not os.path.isfile(cal_file) and write and ok:
        new_file(cal_file, page)
    ok &= check(os.path.isfile(cal_file) and read(cal_file) == page, "cal_page.bin equals the page in the data flash")
    ok &= not_the_other(r, o, page)
    if ok:
        ok &= sums(r, write)
    return ok, pm, q, at


def identify(r, o, write=False):
    """Everything two reads say about this radio. Returns (sound, device record, program flash, data flash). 'sound' does not mean
    that FP3 may go on it: that is dev['install']."""
    ok, pm, q, at = whole_backup(r, o, write)
    if at is None:
        return False, None, pm, q
    page = q[at:at + SECTOR]
    # the chips
    recs = [chips(r.p("backup", x))[1] for x in ("read1", "read2")]
    if recs[0]:
        ids, source = recs[0], "read from the radio"
        ok &= check(recs[0] == recs[1], "both reads name the same chips")
    elif r.name == "A":
        rec = json.loads(read(os.path.join(KIT, "m17link", "docs", "hardware", "dm32_identity.json")).decode("utf-8"))
        ids = {"progmem": rec["program_flash_jedec"].replace(" ", "").lower(), "q128": rec["data_flash_jedec"].replace(" ", "").lower()}
        source = "from the recorded identity of radio A"
    else:
        ids, source = {}, "not known"
    known = REL["flash_chips"]
    for mem, what in (("progmem", "program flash"), ("q128", "data flash")):
        ok &= check(ids.get(mem) in known[mem], f"{what} chip {ids.get(mem, '?')} ({source}): " + known[mem].get(ids.get(mem), "NOT one that the firmware's driver knows"))
    # the stock firmware: known by the codec bytes, which differ between versions
    ok &= check(not blank(pm[:APP_BASE]), "the bootloader area is not empty")
    word = pm[APP_BASE:APP_BASE + 4]
    ok &= check(word == VENDOR_WORD, "the backup holds the maker's firmware" if word == VENDOR_WORD else
                "the backup holds " + ("a RadioFoundry image, not the maker's firmware" if word == RF_WORD else f"something unknown at 0xC000 ({word.hex(' ')})"))
    text = sorted({x.decode() for x in re.findall(rb"DM32\.[0-9A-Z]{2,4}\.[0-9A-Z]{2,3}\.[0-9]{3}", pm[APP_BASE:])})
    say("INFO", "version text found in the flash: " + (", ".join(text) or "none"))
    tool = codec_tool()
    prof = tool.identify(pm, board="dm32")
    key = tool.codec_map(tool.carve(pm, prof)[0])["profile"] if prof else None
    rule = REL["stock_versions"].get(key or "", {})
    check(prof is not None, f"stock codec recognised: {key} ({rule.get('version', prof['name'])})" if prof else
          "stock codec NOT recognised: an unknown stock version. Stop here and send the version text, not the files")
    ok &= prof is not None
    sf = stock_file(r)
    if sf and prof:
        s = read(sf)
        ok &= check(s[:9] == b"BFUV32-V2" and len(s) > 256 and pm[APP_BASE:APP_BASE + len(s) - 256] == s[256:], f"{os.path.basename(sf)} is exactly the firmware in this radio's backup")
    install = bool(rule.get("install"))
    say("PASS" if install else "WARN", f"FP3 on this stock version: {rule.get('state', 'never looked at')}")
    dev = {"radio": r.name, "chips": ids, "chips_source": source, "bootloader_sha256": sha(pm[:APP_BASE]), "application_sha256": sha(pm[APP_BASE:]),
           "progmem_sha256": sha(pm), "stock_codec": key, "stock_version": rule.get("version"), "expected_rf_section": rule.get("rf_section"),
           "calibration_address": "0x%06X" % at, "calibration_sha256": sha(page), "install": install, "simulated": r.simulated}
    ok &= same_device(r, dev, write and ok)
    return ok, dev, pm, q


def same_device(r, dev, write):
    """device.json: the first identification is the record, and every later run must find the same radio"""
    p, keys = r.p("fp3", "device.json"), ("radio", "chips", "progmem_sha256", "stock_codec", "calibration_address", "calibration_sha256")
    if os.path.isfile(p):
        old = json.loads(read(p).decode("utf-8"))
        bad = [k for k in keys if old.get(k) != dev[k]]
        return check(not bad, f"device.json describes the same radio {r.name}" if not bad else "device.json describes another radio or backup: " + ", ".join(bad))
    if write:
        new_file(p, dump_json(dict(dev, identified=stamp())))
        return True
    return check(False, "no device.json: run 'identify' first")


def not_the_other(r, o, page):
    """a copied, renamed or swapped backup: the calibration page is the radio's fingerprint"""
    other, p = None, o.p("backup", "read1", "q128.bin")
    if os.path.isfile(p):
        q = read(p)
        pages = cal_pages(q) if len(q) == DATAFLASH else []
        other = q[pages[0]:pages[0] + SECTOR] if pages else None
    if other is None:
        if r.name == "A":
            say("INFO", "radio B has no backup yet: nothing to compare with")
            return True
        return check(False, f"radio A's backup is not in {o.p('backup')}: a copied folder cannot be ruled out (give --other-root)")
    return check(other != page, f"the calibration differs from radio {o.name}'s backup: two radios, two backups")


def stamp():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


# ---- the merged image ---------------------------------------------------------------------------------
def own_slot(pm):
    """the codec slot as this radio's own flash gives it"""
    tool = codec_tool()
    prof, code, tables = tool.extract(pm, board="dm32")
    return tool.slot_bytes(prof, code, tables)


def merged_ok(r, app, pm):
    ok, m = f2.merged_layout(app, r.merged)
    slot = codec_tool().parse_slot(m[SLOT_OFF:])
    ok &= check(slot is not None, "the codec slot is complete (header and CRC)")
    ok &= check(m[SLOT_OFF:] == own_slot(pm), f"the codec is radio {r.name}'s own: byte for byte what its own flash gives")
    return ok, m


def protected(r, write=False):
    """The owner's files that nothing here may change: backup, ways back, FP2's images. Listed once, compared in every later step."""
    p = r.p("fp3", "PROTECTED.sha256")
    if not os.path.isfile(p):
        if not write:
            return check(False, "no list of protected files: run 'prepare' first")
        files = [os.path.join(r.p("backup"), *n.split("/")) for n in BACKUP + ("SHA256SUMS.txt",)] + [r.restore]
        for pat in ("m17link/*.bin", "stock/*.bin", "*FP2*.zip", "m17link/*FP2*.zip"):
            files += sorted(glob.glob(os.path.join(glob.escape(r.root), *pat.split("/"))))
        new_file(p, "".join(f"{sha(read(f))}  {os.path.relpath(f, r.root).replace(os.sep, '/')}\n" for f in files).encode("utf-8"))
    rows = [x.split("  ", 1) for x in read(p).decode("utf-8").splitlines() if x]
    bad = [n for h, n in rows if not os.path.isfile(r.p(n)) or sha(read(r.p(n))) != h]
    return check(rows and not bad, f"{len(rows)} protected files unchanged" + (" (FP2's among them)" if any("FP2" in n for _, n in rows) else "") if not bad else
                 "protected files changed or missing: " + ", ".join(bad))


def tool_files(r, folder):
    """What stubtool.py loads beside itself: the protected flash regions, the boards, the loader for the radio. The same revision, or nothing is started."""
    want = REL["tool_files"][folder]
    bad = [n for n, h in want["files"].items() if not os.path.isfile(r.p(folder, n)) or sha(read(r.p(folder, n)).replace(b"\r\n", b"\n")) != h]
    return check(not bad, f"{folder}: the {len(want['files'])} files that the tool loads are those of revision {want['commit'][:8]}" if not bad else
                 f"{folder}: not the files of revision {want['commit'][:8]}: " + ", ".join(bad[:4]) + (f" and {len(bad) - 4} more" if len(bad) > 4 else ""))


# ---- reading a radio ----------------------------------------------------------------------------------
def read_command(r, what, port, folder, at=None):
    """The one command shape this kit starts: RadioFoundry's stubtool with read options only."""
    tool = r.p("RadioFoundry", "stub", "stubtool.py")
    args = [port, "--board", "dm32", "--slow-cable", "--probe", "--progmem", os.path.join(folder, "progmem.bin")]
    args += ["--q128", os.path.join(folder, "q128.bin")] if at is None else ["--q128", os.path.join(folder, "cal.bin"), "--q128-range", f"0x{at:X}:0x{at + SECTOR:X}"]
    assert {x for x in args if x.startswith("-")} <= SAFE_READ, "read-only options only"
    return tool, args


def start_tool(tool, args, held=None):
    """Starts the tool and yields what it says, as it says it. Into a pipe Python keeps 8 KB back: the tool then asks for the radio and nobody
    sees it, which on Windows looked like a kit that hangs. -u and the variable stop that; the variable also reaches what the tool starts."""
    fds = getattr(held, "fds", ()) if os.name == "posix" else ()   # the port's locks: they last as long as the tool, also if this kit is killed (S8-55)
    p = subprocess.Popen([sys.executable, "-u", "-X", "utf8", tool] + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         env=dict(os.environ, PYTHONUNBUFFERED="1"), pass_fds=fds)
    for raw in iter(lambda: p.stdout.read1(4096), b""):
        yield raw.decode("utf-8", "replace")
    yield p.wait()


def port_guard(port):
    """Holds the port against the other programs of this computer (contract C3) around a client that knows no lock. This file also runs
    alone, without the SDK: a COM port is still safe, Windows opens it for one program only. Elsewhere nothing is opened."""
    sdk = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "host", "sdk", "python")
    if os.path.isdir(sdk) and sdk not in sys.path:
        sys.path.append(sdk)
    try:
        from m17link.lease import hold_port
    except ImportError:
        if re.fullmatch(r"COM[0-9]{1,3}", port):
            return contextlib.nullcontext()
        raise OSError(f"{port} was not opened: without the M17Link SDK beside this tool nobody can tell whether another program has it") from None
    return hold_port(port, "diagnostics", os.path.basename(__file__))


def cmd_read(a):
    print("Read one radio (READ ONLY: the tool gets no write option)\n")
    r, _ = radios(a)
    what = a.what
    if not a.port or not re.fullmatch(r"COM[0-9]{1,3}|/dev/tty[A-Za-z0-9]+", a.port):
        die("--port must look like COM4 (Device Manager shows the number)")
    backup, at = what in ("read1", "read2"), None
    if not backup:
        dev = json.loads(read(need(r.p("fp3", "device.json"), "device.json (run 'identify' first)")).decode("utf-8"))
        at = None if a.data_flash else int(dev["calibration_address"], 16)
    folder = r.p("backup", what) if backup else r.p("fp3", "reads", what + "-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    if os.path.exists(folder):
        die(f"{folder} exists; nothing is overwritten", 1)
    part = folder + ".partial"
    tool, args = read_command(r, what, a.port, part, at)
    print("  " + subprocess.list2cmdline(["py", tool] + args))
    if not a.run:
        print("\nNothing was started. Add --run to start it from here.")
        return 0
    if not f2.pinned(tool, REL["install_tools"]["stubtool_sha256"], f"RadioFoundry stubtool, revision {REL['install_tools']['stubtool_commit'][:8]}") or not tool_files(r, "RadioFoundry"):
        die("this is not the tool that this kit was checked with; nothing was started", 1)
    print(f"\nRadio {r.name} on {a.port}, radio OFF, dummy load on, nobody touches PTT. Type READ {r.name} to start:")
    sys.stdout.flush()
    if sys.stdin.readline().strip() != f"READ {r.name}":
        die("not confirmed; nothing was started", 1)
    held = contextlib.ExitStack()
    try:
        lock = held.enter_context(port_guard(a.port))
    except Exception as e:                      # another program has it, or nobody can tell
        die(f"nothing was started: {e}", 1)
    if os.path.exists(part):                    # a cut read is kept aside, never taken for a whole one
        os.replace(part, part + "-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    os.makedirs(part)
    started, lines = stamp(), []
    print("Started. The tool says when to switch the radio on.", flush=True)
    with held:
        for t in start_tool(tool, args, lock):
            if isinstance(t, int):
                rc = t
                break
            lines.append(t)
            sys.stdout.write(t)
            sys.stdout.flush()
    text = re.sub(r"[^\n]*\r(?!\n)", "", "".join(lines)).replace("\r\n", "\n")      # without the progress lines
    if rc:
        die(f"the read stopped (code {rc}); what arrived is in {part} and is not used", 1)
    rec = {"radio": r.name, "what": what, "port": a.port, "started": started, "finished": stamp(), "tool_sha256": REL["install_tools"]["stubtool_sha256"],
           "options": [x for x in args if x.startswith("-")], "output": text,
           "sha256": {n: sha(read(os.path.join(part, n))) for n in sorted(os.listdir(part))}}
    with open(os.path.join(part, "read.json"), "xb") as f:
        f.write(dump_json(rec))
    os.replace(part, folder)
    if not check(set(chips(folder)[1]) == {"progmem", "q128"}, "the read names both chips"):
        return f2.result(False, "", "READ INCOMPLETE - stop")
    return f2.result(True, f"READ DONE - {folder}. Switch the radio off", "")


def newest(r, what, after=None):
    """the newest finished read of this kind: (record, chips, program flash, calibration page, data flash or None)"""
    at = json.loads(read(need(r.p("fp3", "device.json"), "device.json (run 'identify' first)")).decode("utf-8"))["calibration_address"]
    found = sorted(d for d in glob.glob(os.path.join(glob.escape(r.p("fp3", "reads")), what + "-*")) if re.search(r"-\d{8}-\d{6}$", d) and os.path.isfile(os.path.join(d, "read.json")))
    if not found:
        die(f"no finished '{what}' read of radio {r.name}: run 'read --what {what} --run'")
    d = found[-1]
    rec, ids = chips(d)
    say("INFO", f"read used: {d}, finished {rec['finished']}")
    ok = check(rec["radio"] == r.name and rec["what"] == what and all(sha(read(os.path.join(d, n))) == h for n, h in rec["sha256"].items()), "its files are as they were read")
    when = datetime.datetime.strptime(rec["finished"], "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=datetime.timezone.utc).timestamp()
    ok &= check(-300 < time.time() - when < MAX_AGE, f"it is less than {MAX_AGE // 3600} hours old")
    if after:
        ok &= check(rec["started"] >= after["finished"], "it was made after the 'now' read before the install")
    q = os.path.join(d, "q128.bin")
    q = read(q) if os.path.isfile(q) else None
    cal = q[int(at, 16):int(at, 16) + SECTOR] if q else read(need(os.path.join(d, "cal.bin"), "calibration read"))
    return ok, rec, ids, read(os.path.join(d, "progmem.bin")), cal, q


def is_the_other(o, at, ids, cal):
    """The radio on the cable is the other one. Only this radio's address was read, and the other one's page may be elsewhere: then the same place in
    its backup and its chips tell."""
    page, q, rec = o.p("backup", "cal_page.bin"), o.p("backup", "read1/q128.bin"), o.p("fp3", "device.json")
    if os.path.isfile(page) and cal == read(page):
        return True
    return os.path.isfile(q) and os.path.isfile(rec) and cal == read(q)[at:at + SECTOR] and json.loads(read(rec).decode("utf-8"))["chips"] == ids


def on_the_cable(r, o, dev, ids, pmn, cal, pm):
    """the radio that was read is the named one: chips, calibration page and bootloader"""
    want = read(r.p("backup", "cal_page.bin"))
    ok = check(cal == want, f"the radio on the cable is radio {r.name}: its calibration page equals its backup")
    if not ok and is_the_other(o, int(dev["calibration_address"], 16), ids, cal):
        say("FAIL", f"it is radio {o.name}: take it off the cable")
    ok &= check(ids == dev["chips"], f"the same flash chips: {ids}")
    return check(len(pmn) == PROGMEM and pmn[:APP_BASE] == pm[:APP_BASE], "the whole program flash was read, and the bootloader is the backup's") and ok


# ---- commands -----------------------------------------------------------------------------------------
def kit_ok(quiet=True):
    ok, man = f2.verify_kit(quiet=quiet)
    if not ok:
        die("the kit failed its own integrity check (run: FP3.bat verify)", 1)
    say("INFO", f"this kit holds {holds(man)}; {kind()}")
    return man


def cmd_verify(a):
    print("Kit integrity (offline)\n")
    ok, man = f2.verify_kit()
    c = REL.get("candidate") or {}
    if REL.get("backup_only"):
        return f2.result(ok, "KIT PASS - it holds no firmware and nothing to install", "KIT FAIL - do not use this kit")
    if man:
        print(f"\nThis kit holds {holds(man)}\n  {kind()}\n  firmware {man['source']['commit']}, profile {man['profile']}, RadioFoundry {man['radiofoundry']['commit'][:8]}")
        for x in c.get("undefined") or []:
            print(f"  not defined yet: {x}")
        for k, v in (c.get("verification") or {}).items():
            print(f"  {k}: {v.get('result') or 'NOT DONE'}")
        p = pins()
        gw, host = p.get("gateway") or {}, p.get("host_interface") or {}
        print(f"Belongs together (RELEASE_MANIFEST.json, {p.get('state', 'MISSING')}):\n  Gateway {gw.get('commit') or 'NOT PINNED'}\n  host contract revision {host.get('contract_revision') or 'NOT PINNED'}"
              f"\n  HD LIVE over USB: {(host.get('hd_live_usb') or {}).get('state', 'NOT DEFINED')}")
        for k, v in (p.get("findings") or {}).items():
            print(f"  {k}: " + (f"closed in {v['closed_in'][:7]}" if v.get("closed_in") else "OPEN - " + v["what"]))
    return f2.result(ok, "KIT PASS" + ("" if approved(man) else " - the files are whole. NOT INSTALLATION-READY"), "KIT FAIL - do not use this kit")


def app(man, work):
    data = f2.app_image(man)
    say("INFO", "APPLICATION-ONLY: it has no codec, and it is not the file that is written")
    return data, f2.judge(f2.preflight(f2.stage(data, work), work, ["--release-only"], "pf-fp3-app"), man)


def workdir():
    d = os.path.join(KIT, "work")
    os.makedirs(d, exist_ok=True)
    return d


def cmd_app(a):
    print("The application-only image (offline)\n")
    man = kit_ok()
    _, ok = app(man, workdir())
    return f2.result(ok, "APP PASS - image, map and flags agree" + ("" if approved(man) else ". NOT INSTALLATION-READY: this kit holds " + holds(man)), "APP FAIL - stop")


def classify(data, man):
    """(kind, detail, may it be written). Only a merged image of this kit's candidate can ever be written, and only by the later steps."""
    names = {x["sha256"]: x["name"] for x in REL["known_images"]}
    names[man["image"]["sha256"]] = f"{f2.NAME} ({holds(man)})"
    if data[:9] == b"BFUV32-V2":
        return "STOCK FILE", "the maker's update file, SHA-256 " + sha(data)[:16]
    if len(data) == PROGMEM:
        w = data[APP_BASE:APP_BASE + 4]
        return "PROGRAM-FLASH READ", "of a radio with " + ("the maker's firmware" if w == VENDOR_WORD else "a RadioFoundry image" if w == RF_WORD else "unknown firmware")
    if len(data) == DATAFLASH:
        return "DATA-FLASH READ", "calibration page at " + (", ".join("0x%06X" % x for x in cal_pages(data)) or "none")
    if len(data) == SECTOR and data[-1] == CAL_ID and data[:8] == CAL_HEADER:
        return "CALIBRATION PAGE", "belongs to one radio only"
    if data[:4] == RF_WORD:
        sizes = {x["sha256"]: x["bytes"] for x in REL["known_images"]}
        sizes[man["image"]["sha256"]] = man["image"]["bytes"]
        who = next((names[h] for h, n in sizes.items() if sha(data[:n]) == h), "an image this kit does not know")
        if len(data) > SLOT_OFF:
            s = codec_tool().parse_slot(data[SLOT_OFF:])
            return "MERGED IMAGE", f"{who}, " + (f"codec with code SHA-256 {s['code_sha256'][:16]}" if s else "but its codec slot is DAMAGED")
        return "APPLICATION-ONLY IMAGE", f"{who}. No codec: never write this file"
    if data[:4] == VENDOR_WORD:
        return "STOCK APPLICATION AREA", "as in app_from_dump.bin: the way back of the radio it was read from"
    return "UNKNOWN", "not a file this kit knows"


def cmd_classify(a):
    man = kit_ok()
    data = read(need(a.file, "file"))
    kind, detail = classify(data, man)
    print(f"\n{a.file}\n  {len(data):,} bytes, SHA-256 {sha(data)}\n  {kind}: {detail}")
    return 0 if kind != "UNKNOWN" else 1


def cmd_gateway(a):
    print("Does this Gateway belong to this firmware? (files only)\n")
    man = kit_ok()
    want = (pins().get("gateway") or {}).get("commit")
    found = re.search(r"^revision=([0-9a-f]{7,40})\s*$", read(need(a.file, "the Gateway's RELEASE file")).decode("utf-8", "replace"), re.M)
    if not check(bool(want), f"this kit names one Gateway: {want or 'none is pinned yet'}"):
        return f2.result(False, "", "GATEWAY NOT PINNED - keep its transmit off")
    ok = check(bool(found) and want.startswith(found.group(1)), f"the Gateway is that one: {found.group(1) if found else 'the file names no revision (or it was built from changed files)'}")
    return finish(ok, None, man, "GATEWAY PASS - it belongs to this firmware. This is not a transmit approval", "GATEWAY FAIL - another Gateway: keep its transmit off")


def cmd_backup(a):
    print("Is the backup whole, and this radio's? (files only)\n")
    r, o = radios(a)
    kit_ok()
    ok, _, _, _ = whole_backup(r, o, write=True)
    if not ok:
        return f2.result(False, "", "BACKUP FAIL - change nothing on this radio. Keep the files and send this output, not the files")
    if a.copy:
        c, files = os.path.abspath(a.copy), BACKUP + ("SHA256SUMS.txt",)
        if f2.inside(c, r.root) or f2.inside(c, o.root):
            die("the copy must be outside both radios' folders", 1)
        bad = [n for n in files if not os.path.isfile(os.path.join(c, *n.split("/"))) or sha(read(os.path.join(c, *n.split("/")))) != sha(read(r.p("backup", n)))]
        if not check(not bad, f"the copy in {c} holds the same {len(files)} files" if not bad else f"the copy in {c} is missing or different: " + ", ".join(bad)):
            return f2.result(False, "", "BACKUP COPY FAIL - copy the folder again; the backup itself is whole")
    else:
        say("WARN", "no second copy was checked: copy the folder to another disk and run this again with --copy")
    return f2.result(True, f"BACKUP PASS - radio {r.name}" + (", and its copy" if a.copy else "") + ". It says nothing about which firmware may go on it", "")


def cmd_identify(a):
    print("Who is this radio? From its two reads (files only)\n")
    r, o = radios(a)
    kit_ok()
    ok, dev, _, _ = identify(r, o, write=True)
    if not ok:
        return f2.result(False, "", "IDENTIFY FAIL - stop. Nothing about this radio is assumed")
    if not dev["install"]:
        say("WARN", "the backup is good, but FP3 is NOT approved for this stock version. This radio stays as it is")
    return f2.result(True, f"IDENTIFIED - radio {r.name}, {dev['stock_version'] or dev['stock_codec']}, calibration at {dev['calibration_address']}; "
                     + ("stock version accepted" if dev["install"] else "NOT ACCEPTED for FP3 yet") + ". This is not an install approval", "")


def cmd_prereq(a):
    print("Is everything here that an install needs, apart from the firmware? (files only)\n")
    r, o = radios(a)
    man = kit_ok()
    print("Backup and identity:")
    ok, dev, pm, _ = identify(r, o)
    if not ok:
        return f2.result(False, "", "PREREQUISITES FAIL - the backup and the identity come first")
    print("Tools:")
    t = REL["install_tools"]
    for n, want, what in (("RadioFoundry/stub/stubtool.py", t["stubtool_sha256"], f"RadioFoundry {t['stubtool_commit'][:8]}: reads and writes the radio"),
                          ("RadioFoundry-m17/stub/stubtool.py", man["stubtool_sha256"], f"RadioFoundry {man['radiofoundry']['commit'][:8]}: rehearsal and diagnosis"),
                          ("DM32-Trunking/tools/dm32-stubtool.py", t["front_end_sha256"], f"DM32-Trunking {t['front_end_commit'][:8]}: the front end of the install")):
        there = os.path.isfile(r.p(n))
        ok &= check(there and sha(read(r.p(n)).replace(b"\r\n", b"\n")) == want, f"{r.p(n)} is {what}" if there else f"missing: {r.p(n)} ({what})")
    ok &= tool_files(r, "RadioFoundry")
    ok &= tool_files(r, "RadioFoundry-m17")
    print("Stock file and ways back:")
    if dev["stock_codec"] == "dm32-nrf-049":
        ok &= check(stock_file(r) is not None, "the maker's file is in " + r.p("stock"))
    if os.path.isfile(r.restore):
        ok &= f2.restore_file(r.ns(), pm)
    else:
        say("INFO", f"{r.restore} is not there yet: 'prepare' makes it from the backup")
    if r.previous:
        prev, p = REL["previous"], read(r.previous) if os.path.isfile(r.previous) else b""
        ok &= check(sha(p[:prev["bytes"]]) == prev["sha256"] and p[SLOT_OFF:] == own_slot(pm), f"{r.previous} is {prev['name']}, with radio {r.name}'s own codec" if p else f"missing: {r.previous}, the way back to {prev['name']}")
    if not dev["install"]:
        ok = check(False, f"FP3 is not approved for {dev['stock_version'] or dev['stock_codec']}")
    return f2.result(ok, f"PREREQUISITES PASS - radio {r.name}, {dev['stock_version']}, calibration at {dev['calibration_address']}. It waits for an approved firmware; this is not an install approval",
                     "PREREQUISITES FAIL - put right what is marked, then run this again")


def cmd_storage(a):
    print("What will the firmware find in this radio's data flash? (the backup only; nothing is written anywhere)\n")
    r, o = radios(a)
    kit_ok()
    ok, _, _, _ = identify(r, o)
    if not ok:
        return f2.result(False, "", "STORAGE CHECK FAIL - the backup and the identity come first")
    st = _load(os.path.join(KIT, "fp3_storage.py"), "fp3_storage")
    x = st.analyse(read(r.p("backup", "read1", "q128.bin")))          # identify has shown that both reads are the same
    print("\n" + "\n".join(st.report(x)) + "\n")
    rec, _ = chips(r.p("backup", "read1"))
    say("INFO", "this is the flash as it was when the backup was read" + (f" ({rec['finished']})" if rec else " (no reading log: the date is not recorded)"))
    if r.previous:
        say("WARN", f"radio {r.name} runs {REL['previous']['name']} now. If that was installed after this backup, the radio's data flash has changed since")
    return f2.result(True, f"STORAGE CHECK DONE - radio {r.name}: " + ("a storage claim WOULD BE REQUIRED" if x["claim_required"] else "no storage claim needed")
                     + ". It approves nothing", "")


def cmd_prepare(a):
    print("Prepare this radio's files (on this computer)\n")
    r, o = radios(a)
    man = kit_ok()
    ok, dev, pm, _ = identify(r, o)
    if not ok:
        return f2.result(False, "", "PREPARE FAIL - nothing was written")
    if not os.path.isfile(r.restore):
        new_file(r.restore, pm[APP_BASE:])
    ok = f2.restore_file(r.ns(), pm) and protected(r, write=True)
    if not ok:
        return f2.result(False, "", "PREPARE FAIL - do not install")
    if not (r.simulated or approved(man)):
        say("WARN", "no merged image was made: this kit holds " + holds(man))
        return finish(True, r, man, "", "")
    data = f2.app_image(man)
    if not os.path.isfile(r.merged):
        image = os.path.join(f2.stage(data, workdir()), "rfoundry_dm32.bin")
        rc, txt = f2.run([f2.CODEC_TOOL, "--board", "dm32", "--stock", r.p("backup", "read1", "progmem.bin"), "--image", image, "-o", r.merged])
        print(txt.rstrip())
        if rc or not os.path.isfile(r.merged):
            die("the codec tool did not write a merged image", 1)
    ok, m = merged_ok(r, data, pm)
    sf = stock_file(r)
    if sf:
        ok &= check(codec_tool().slot_bytes(*codec_tool().extract(read(sf), board="dm32")) == m[SLOT_OFF:], f"{os.path.basename(sf)} gives the same codec")
    if ok and not os.path.isfile(r.merged + ".json"):
        new_file(r.merged + ".json", dump_json({"kind": "MERGED: the file that is written to this radio, private", "radio": r.name, "firmware_kind": REL["firmware_kind"], "sha256": sha(m), "bytes": len(m),
                                                "application_sha256": man["image"]["sha256"], "codec": dev["stock_codec"], "calibration_sha256": dev["calibration_sha256"], "holds": holds(man)}))
    return finish(ok, r, man, "PREPARED - this is not an install approval", "PREPARE FAIL - do not use the file")


def binding(r, dev, m):
    """the merged image was made for this very radio"""
    j = json.loads(read(need(r.merged + ".json", "record of the merged image")).decode("utf-8"))
    return check(j["radio"] == r.name and j["sha256"] == sha(m) and j["calibration_sha256"] == dev["calibration_sha256"], f"the merged image was made for radio {r.name}, and is unchanged")


def other_fp3(r):
    """merged images that another FP3 kit (the other firmware kind, or an earlier one) made for this radio: [(path, bytes, record)]"""
    cal, out = sha(read(r.p("backup", "cal_page.bin"))), []
    for p in sorted(glob.glob(os.path.join(glob.escape(r.p("fp3")), "*-MERGED-RADIO-*.bin"))):
        if os.path.normcase(p) == os.path.normcase(r.merged) or not os.path.isfile(p + ".json"):
            continue
        j, m = json.loads(read(p + ".json").decode("utf-8")), read(p)
        if j["radio"] == r.name and j["sha256"] == sha(m) and j["calibration_sha256"] == cal:
            out.append((p, m, j))
    return out


def files_ready(r, o, man, now=None):
    data, ok = app(man, workdir())
    print("Radio and backup:")
    sound, dev, pm, _ = identify(r, o)
    if not sound:
        return False, None, pm, None
    print("Merged image:")
    good, m = merged_ok(r, data, pm)
    ok &= good and binding(r, dev, m)
    ok &= check(dev["install"], "FP3 is approved for this stock version" if dev["install"] else f"FP3 is NOT approved for {dev['stock_version'] or dev['stock_codec']}")
    if dev["stock_codec"] == "dm32-nrf-049" and check(stock_file(r) is not None, "the maker's file is in " + r.p("stock") + ": the second, independent check needs it"):
        # M17Link's own preflight knows this stock version. Its calibration page is looked for where this radio's backup has it
        rep = f2.preflight(f2.stage(data, workdir()), workdir(), f2.full_args(r.ns(), r.merged) + ["--calibration-page", dev["calibration_address"]], "pf-fp3-merged")
        ok &= f2.judge(rep, man, ("codec", "backup", "stock", "calibration", "recovery"))
    elif dev["stock_codec"] == "dm32-nrf-049":
        ok = False
    print("Ways back:")
    ok &= f2.restore_file(r.ns(), pm)
    ok &= protected(r)
    print("Tools:")
    if not (tool_files(r, "RadioFoundry") and tool_files(r, "RadioFoundry-m17")):
        return False, dev, pm, m                # the rehearsal would run them
    print("Rehearsal on a simulated radio:")
    ok &= f2.rehearsal(r.ns(), man, m, now)
    return ok, dev, pm, m


def cmd_rehearse(a):
    print("Install, interruptions and rollback on a SIMULATED radio with this radio's flash (no port is opened)\n")
    r, o = radios(a)
    man = kit_ok()
    ok, _, pm, _ = identify(r, o)
    ok = ok and tool_files(r, "RadioFoundry") and tool_files(r, "RadioFoundry-m17")
    if ok:
        ok, m = merged_ok(r, f2.app_image(man), pm)
        ok = ok and f2.rehearsal(r.ns(), man, m)
    return finish(ok, r, man, "REHEARSAL PASS (SIMULATION; it says nothing about cable or radio)", "REHEARSAL FAIL - do not install")


def cmd_ready(a):
    print("Everything that files can show before the supervised install (offline)\n")
    r, o = radios(a)
    man = kit_ok()
    ok = files_ready(r, o, man)[0]
    return finish(ok, r, man, "OFFLINE GO - next: read the radio (read --what now) and run 'connected'", "NO-GO - do not install")


def cmd_connected(a):
    print("The radio on the cable against its backup, and what it holds now (files only)\n")
    r, o = radios(a)
    man = kit_ok()
    if a.port and not re.fullmatch(r"COM[0-9]{1,3}", a.port):
        die("--port must look like COM4")
    sound, dev, pm, _ = identify(r, o)
    if not sound:
        return f2.result(False, "", "NO-GO - do not install")
    ok, _, ids, now, cal, _ = newest(r, "now")
    ok &= on_the_cable(r, o, dev, ids, now, cal, pm)
    m, prev, what = read(need(r.merged, "merged image (run 'prepare')")), REL["previous"], None
    if now == pm:
        what = "the maker's firmware, exactly as in the backup"
    elif now[APP_BASE:APP_BASE + len(m)] == m:
        what = "FP3 already"
    elif r.previous and sha(now[APP_BASE:APP_BASE + prev["bytes"]]) == prev["sha256"]:
        p = read(r.previous) if os.path.isfile(r.previous) else None
        if check(p is not None and now[APP_BASE:APP_BASE + len(p)] == p, f"your {prev['name']} merged image is exactly what the radio holds: the way back to it is ready"):
            what = f"{prev['name']}, commit {prev['commit'][:7]}"
    else:
        p, _, j = next((x for x in other_fp3(r) if now[APP_BASE:APP_BASE + len(x[1])] == x[1]), (None, None, None))
        if p:
            what = f"{j['firmware_kind'].upper()} FP3, exactly {os.path.basename(p)}: the way back to it is ready"
    ok &= check(what is not None, f"the radio holds {what or 'something this kit does not know: stop and ask'}")
    if ok:
        ok, _, _, m = files_ready(r, o, man, now)
    if ok and approved(man) and not r.simulated:
        t = r.p("DM32-Trunking", "tools", "dm32-stubtool.py")
        print("\nThe operator's own command, to run by hand after the approval in INSTALL_HE.md (this kit does not run it):\n  "
              + subprocess.list2cmdline(["py", "-u", t, "--upstream", r.p("RadioFoundry"), a.port or "COMx", "--board", "dm32", "--slow-cable", "--baud", "off", "--write-app", r.merged])
              + f"\n  file SHA-256 {sha(m)}\n  {kind()}" + (". It CAN TRANSMIT: the install approval must say so" if REL["can_transmit"] else ""))
    return finish(ok, r, man, f"CONNECTED GO - radio {r.name} and its files pass. The install needs the operator's approval", "NO-GO - do not install")


def differ(got, want):
    d = [s for s in range(0, len(want), SECTOR) if got[s:s + SECTOR] != want[s:s + SECTOR]]
    say("INFO", f"{len(d)} sectors differ, the first at 0x{d[0]:06X}" + (" (BOOTLOADER: stop and ask, write nothing)" if d[0] < APP_BASE else "") if d else "the sizes differ")


def data_flash(r, q, before):
    """after a write the data flash is what it was: only a full read shows that (--data-flash)"""
    if q is None:
        say("INFO", "data flash: only the calibration page was read again (a full comparison needs --data-flash on both reads)")
        return True
    if before is None:
        same = q == read(r.p("backup", "read1", "q128.bin"))
        say("INFO", "data flash: " + ("equal to the backup" if same else "differs from the backup, which is normal if the radio was used since; a 'now' read with --data-flash would settle it"))
        return True
    if check(q == before, f"data flash: all {len(q):,} bytes are as before the install"):
        return True
    differ(q, before)
    return False


def cmd_readback(a):
    print("After the install, before the first normal start: the whole program flash against what was meant to be there (files only)\n")
    r, o = radios(a)
    man = kit_ok()
    ok, dev, pm, _ = identify(r, o)
    if not ok:
        return f2.result(False, "", "READBACK FAIL - follow ROLLBACK_HE.md")
    ok, m = merged_ok(r, f2.app_image(man), pm)
    ok &= binding(r, dev, m)
    print("Before the install:")
    good, rec, _, now, _, q0 = newest(r, "now")
    ok &= good
    print("After it:")
    good, _, ids, got, cal, q1 = newest(r, "after", rec)
    ok &= good and on_the_cable(r, o, dev, ids, got, cal, pm)
    want = f2.installed(now, m)
    if not check(got == want, f"the whole program flash is right: bootloader as before, the merged image from 0xC000 ({len(m):,} bytes), the rest as before"):
        differ(got, want)
        ok = False
    ok &= data_flash(r, q1, q0)
    ok &= protected(r)
    return finish(ok, r, man, "READBACK PASS - go on with the acceptance workbook", "READBACK FAIL - do not start the radio normally; follow ROLLBACK_HE.md")


def cmd_restored(a):
    print("After a rollback: the whole program flash against the way back that was taken (files only)\n")
    r, o = radios(a)
    man = kit_ok()
    ok, dev, pm, _ = identify(r, o)
    if not ok:
        return f2.result(False, "", "RESTORE FAIL - follow ROLLBACK_HE.md")
    good, _, ids, got, cal, _ = newest(r, "restored")
    ok &= good and on_the_cable(r, o, dev, ids, got, cal, pm)
    want, what = pm, "the backup"
    if a.to == "previous":
        prev = REL["previous"]
        if not r.previous:
            die(f"radio {r.name} never held {prev['name']}")
        p = read(need(r.previous, f"{prev['name']} merged image"))
        ok &= check(sha(p[:prev["bytes"]]) == prev["sha256"], f"the {prev['name']} image is the one of commit {prev['commit'][:7]}")
        want, what = f2.installed(pm[:APP_BASE] + got[APP_BASE:], p), f"{prev['name']}'s merged image"
    if a.to == "fp3":
        j, p = None, os.path.abspath(need(a.file or die("say which one: --file " + r.p("fp3", "...-MERGED-RADIO-" + r.name + ".bin")), "the earlier FP3 merged image"))
        m, j = next(((m, j) for q, m, j in other_fp3(r) if os.path.normcase(q) == os.path.normcase(p)), (None, None))
        if not check(m is not None, "it is an FP3 image made for this radio, unchanged"):
            return f2.result(False, "", "RESTORE FAIL - follow ROLLBACK_HE.md")
        want, what = f2.installed(pm[:APP_BASE] + got[APP_BASE:], m), f"{os.path.basename(p)} ({j['firmware_kind']})"
    if not check(got == want, f"the whole program flash equals {what}"):
        differ(got, want)
        ok = False
    ok &= protected(r)
    if ok and r.simulated:
        return finish(True, r, man, "", "")
    return f2.result(ok, f"RESTORE PASS - radio {r.name} holds {what}", "RESTORE FAIL - follow ROLLBACK_HE.md")


def guided(a, todo):
    """Several commands in their order, up to the first that does not pass. It adds no check and skips none, and it writes no radio."""
    for i, (title, fn, more) in enumerate(todo, 1):
        print(f"\n===== step {i} of {len(todo)}: {title} =====", flush=True)
        try:
            rc = fn(argparse.Namespace(**dict(vars(a), **more)))
        except SystemExit as e:
            print(f"STOPPED at step {i} of {len(todo)}: {title}. Nothing after it was run.", flush=True)
            raise e
        if rc:
            print(f"STOPPED at step {i} of {len(todo)}: {title}. Nothing after it was run.")
            return rc
    print(f"\nALL STEPS PASSED - radio {a.radio.upper()}" + (": a SIMULATED radio" if radios(a)[0].simulated else ""))
    return 0


def read_step(what):
    return (f"read the radio ({what})", cmd_read, {"what": what, "run": True, "data_flash": what != "restored"})


def cmd_before(a):
    return guided(a, [("identity", cmd_identify, {}), ("prerequisites", cmd_prereq, {}), ("merged image for this radio", cmd_prepare, {}),
                      ("offline preflight and rehearsal", cmd_ready, {}), read_step("now"), ("connected-radio preflight", cmd_connected, {})])


def cmd_after(a):
    return guided(a, [read_step("after"), ("readback", cmd_readback, {})])


def cmd_rolledback(a):
    return guided(a, [read_step("restored"), ("the way back", cmd_restored, {})])


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(errors="backslashreplace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("verify", cmd_verify), ("app", cmd_app), ("classify", cmd_classify), ("gateway", cmd_gateway), ("backup", cmd_backup), ("read", cmd_read), ("identify", cmd_identify), ("prereq", cmd_prereq), ("prepare", cmd_prepare),
                     ("rehearse", cmd_rehearse), ("ready", cmd_ready), ("connected", cmd_connected), ("readback", cmd_readback), ("restored", cmd_restored),
                     ("storage", cmd_storage), ("before", cmd_before), ("after", cmd_after), ("rolledback", cmd_rolledback)):
        p = sub.add_parser(name)
        p.set_defaults(fn=fn)
        if name in ("classify", "gateway"):
            p.add_argument("--file", required=True)
        if name in ("verify", "app", "classify", "gateway"):
            continue
        p.add_argument("--radio", required=True, help="A or B")
        p.add_argument("--root", help="this radio's folder (Windows default: A C:\\dm32, B C:\\dm32-b)")
        p.add_argument("--other-root", help="the other radio's folder")
        if name == "backup":
            p.add_argument("--copy", help="folder of the second copy of <root>\\backup, on another disk")
        if name in ("read", "connected", "before", "after", "rolledback"):
            p.add_argument("--port", help="COM4", required=name in ("before", "after", "rolledback"))
        if name == "read":
            p.add_argument("--what", required=True, choices=("read1", "read2", "now", "after", "restored"))
            p.add_argument("--run", action="store_true", help="start the read; without it the command is only printed")
            p.add_argument("--data-flash", action="store_true", help="now/after: read the whole data flash, not only the calibration page")
        if name in ("restored", "rolledback"):
            p.add_argument("--to", choices=("stock", "previous", "fp3"), default="stock", help="stock; previous = FP2; fp3 = the FP3 image it held before, with --file")
            p.add_argument("--file")
    a = ap.parse_args(argv)
    if REL.get("backup_only") and (a.cmd not in NO_FIRMWARE or a.cmd == "read" and a.what not in ("read1", "read2")):
        die("this is the radio backup kit: it holds no firmware, so there is nothing to prepare, install or compare", 1)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
