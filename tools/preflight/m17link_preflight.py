#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""M17Link preflight: an offline GO / NO-GO report before any hardware step on the DM-32UV.

It reads files only. It never writes to the radio, never flashes, never keys the transmitter and
never opens a serial port, except in the optional read-only ID stage (--read-only-id), which needs
its own approval flag and a typed confirmation, and runs only the RadioFoundry debug-link commands
'ping', 'version' and 'diag'.

    py m17link_preflight.py --release C:\\m17link\\alpha-0.2 [--backup C:\\dm32\\backup]
        [--stock C:\\dm32\\stock\\DM32_NRF_049_20251017.bin] [--merged FILE] [--trunking-kit DIR]
        [--json report.json]

GO means: every file this check can see is what the release and the recorded radio say it should be.
It is not an approval to install. The install itself stays an operator decision (docs/release/
OPERATOR_VALIDATION.md, gate HW2).

Exit code: 0 GO, 1 NO-GO, 2 usage error.
"""
import argparse
import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys

# ---- Facts about this radio (docs/hardware/dm32_identity.json carries the same values) ----------
STOCK_NAME = "DM32_NRF_049_20251017.bin"
STOCK_SHA256 = "aff6b4dc09dcce45847173defba26e94157cc628af86826e21e5af227bdc52dd"
STOCK_SIZE = 873964               # 256-byte BFUV32-V2 header + 873,708 bytes of application
STOCK_HEADER = b"BFUV32-V2"
GENERIC_049_SHA256_PREFIX = "03107b6f"   # DM32.01.01.049.bin: the wrong file for this radio
PROGMEM_SIZE = 1 << 20
DATAFLASH_SIZE = 16 << 20
APP_BASE = 0xC000                 # application start in program flash
CODEC_SLOT = 0xE8000              # stock-codec slot (DM32-Trunking research/23)
APP_LIMIT = CODEC_SLOT - APP_BASE # an M17Link image must end below the codec slot: 901,120 bytes
# Codec code window of DM32.NRF.01.049 in program flash (two known offsets, same bytes)
NRF049_CODE_WINDOWS = (0x0C7914, 0x0C7954)
CODE_LEN = 0x14600
NRF049_CODE_SHA256 = "cd0820a18df0b53bf011907a02d5b649bfbccf030c3d0432f4e363077d67a2c0"
NRF049_TABLES_SHA256 = "10684c33e3cc8238376e455fd96b1c15a863a864420dbbaa4589803c4eb0b0e1"
TABLES_LEN = 12152
SLOT_HEADER = 128
CAL_FIRST, CAL_END, PAGE, CAL_ID = 0x1000, 0xC9000, 0x1000, 2
CAL_HEADER = bytes.fromhex("00400047FFFFFFFF")
CAL_EXPECTED = 0x0B3000
RF_IMAGE_FIRST_WORD = bytes.fromhex("80c02070")    # a RadioFoundry image starts with this
VENDOR_FIRST_WORD = bytes.fromhex("2c1101c0")      # the stock application's first word (STAGE_MAGIC)
RF_PIN = "56417e3e"

# Features that must stay in the build (Phase 4 brief, section 7) and the RX-only guarantees.
MUST_BE_ON = ["FM", "DMR", "DMR_IP_GATEWAY", "M17", "M17_PACKET", "M17LINK_KISS", "HOSTLINK", "AM_RX",
              "BCAST_FM", "GPS", "NET_PPP", "NET_HTTP", "NET_WEBCTL", "SNMP", "TFTP", "MDNS", "CPS_OPENFW",
              "DEBUGLINK", "WATCHDOG"]
RX_ONLY = {"M17LINK_RX_ONLY": "1", "M17_VOICE": "0", "M17_STATIC_CODEC": "0", "DMR_TRUNK_TX": "0",
           "HOTSPOT": "0", "AIR_RAW": "0", "STUB_ENTRY": "0"}
# RX+TX profiles (m17link-daily, m17link-experimental): the TX guard (overlay 0004) on, no RAM-stub entry, no raw air
RXTX = {"M17LINK_TX_GUARD": "1", "STUB_ENTRY": "0", "AIR_RAW": "0", "HOTSPOT": "0"}
RXTX_GUARD_FUNCS = ("m17link_remote_tx_use", "m17link_remote_tx_grant", "m17link_tx_menu_hold",
                    "m17link_inhibit_clear_allowed", "m17link_input_seen")
# Receive-only images that keep the transmit code but lock the transmitter (CONFIG_M17LINK_RF_LOCK, m17link-fp3-hd-lab): the
# board's transmit entry is a stub, and nothing that starts, feeds or drives the transmitter is linked. The same names as in
# firmware/scripts/build_profiles.sh
RF_LOCKED = {"M17LINK_RF_LOCK": "1", "M17LINK_TX_GUARD": "1", "STUB_ENTRY": "0", "AIR_RAW": "0", "HOTSPOT": "0"}
RF_LOCKED_GUARD = ("m17link_inhibit_clear_allowed", "m17link_tx_inhibited")
RF_LOCKED_NOT_LINKED = ("hrc7000_air_tx_begin", "hrc7000_air_tx_queue", "hrc7000_dmr_tx_begin", "hrc7000_dmr_tx_queue", "hrc7000_dmr_tx_fill",
                        "hrc7000_dmr_tx_listen", "hrc_audio_pcm_tx_gate", "hrc7000_tx_dtmf", "drive_set", "stub_entry_request",
                        r"(?:m17|radio_m17_)?hd_tx_\w+", r"m17hd_link_\w+")
READ_ONLY_COMMANDS = ("ping", "version", "diag")


class Report:
    def __init__(self):
        self.items = []

    def add(self, area, status, what, required=True):
        """status: PASS, FAIL, WARN, SKIP, INFO. A FAIL, or a SKIP of a required check, makes NO-GO."""
        self.items.append({"area": area, "status": status, "check": what, "required": required})

    def verdict(self):
        bad = [i for i in self.items if i["status"] == "FAIL" or (i["status"] == "SKIP" and i["required"])]
        return ("GO" if not bad else "NO-GO"), bad


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def read(path):
    with open(path, "rb") as f:
        return f.read()


# ---- Release folder -------------------------------------------------------------------------------
def find_firmware(release):
    """The RX-only firmware folder inside a release (firmware/<profile>/rfoundry_dm32.bin)."""
    base = os.path.join(release, "firmware")
    if not os.path.isdir(base):
        return None
    for name in sorted(os.listdir(base)):
        d = os.path.join(base, name)
        if os.path.isfile(os.path.join(d, "rfoundry_dm32.bin")):
            return d
    return None


def check_sums(rep, release):
    sums = os.path.join(release, "SHA256SUMS.txt")
    if not os.path.isfile(sums):
        rep.add("release", "FAIL", "SHA256SUMS.txt is missing from the release folder")
        return
    n = bad = missing = 0
    with open(sums, encoding="utf-8") as f:
        for line in f:
            m = re.match(r"^([0-9a-fA-F]{64}) [ *]?(.+?)\s*$", line)
            if not m:
                continue
            n += 1
            p = os.path.join(release, m.group(2).replace("/", os.sep))
            if not os.path.isfile(p):
                missing += 1
                rep.add("release", "FAIL", f"listed in SHA256SUMS.txt but missing: {m.group(2)}")
            elif sha256_file(p) != m.group(1).lower():
                bad += 1
                rep.add("release", "FAIL", f"SHA-256 differs from SHA256SUMS.txt: {m.group(2)} (damaged or changed download)")
    if n == 0:
        rep.add("release", "FAIL", "SHA256SUMS.txt lists no files")
    elif not bad and not missing:
        rep.add("release", "PASS", f"all {n} files match SHA256SUMS.txt")


def check_manifest(rep, release, fw):
    mpath = os.path.join(release, "RELEASE_MANIFEST.json")
    if not os.path.isfile(mpath):
        rep.add("release", "FAIL", "RELEASE_MANIFEST.json is missing")
        return None
    man = json.load(open(mpath, encoding="utf-8"))
    rep.add("release", "INFO", f"release {man.get('release', '?')}, commit {man.get('commit', '?')[:12]}", False)
    if man.get("install_ready") is True:
        rep.add("release", "WARN", "manifest says install_ready=true; this alpha is not meant to say that", False)
    else:
        rep.add("release", "PASS", "manifest keeps install_ready=false (installing needs the operator gates)")
    fwm = man.get("firmware") or {}
    if fw and fwm.get("sha256"):
        got = sha256_file(os.path.join(fw, "rfoundry_dm32.bin"))
        rep.add("firmware", "PASS" if got == fwm["sha256"] else "FAIL",
                f"image SHA-256 {'matches' if got == fwm['sha256'] else 'differs from'} the manifest ({got[:16]}...)")
    elif fw:
        rep.add("firmware", "FAIL", "manifest has no firmware.sha256")
    if fwm.get("profile") and fwm["profile"] != "daily-rx-only-novoice":
        rep.add("firmware", "FAIL", f"manifest profile is {fwm['profile']}; only daily-rx-only-novoice is released")
    return man


def parse_flags(text):
    return dict(re.findall(r"-DCONFIG_([A-Z0-9_]+)=([0-9]+)", text))


def live_map(text):
    """The part of a GNU ld map after the discarded sections: what is really in the image."""
    i = text.find("Linker script and memory map")
    return text[i:] if i >= 0 else ""


def check_image(rep, fw, rxtx=False, rf_locked=False):
    binp = os.path.join(fw, "rfoundry_dm32.bin")
    img = read(binp)
    rep.add("firmware", "INFO", f"image {binp}: {len(img):,} bytes, SHA-256 {sha(img)}", False)
    if img[:9] == STOCK_HEADER:
        rep.add("firmware", "FAIL", "the image has a BFUV32-V2 header: that is a stock-format file, not the M17Link image")
        return
    w = img[:4]
    rep.add("firmware", "PASS" if w == RF_IMAGE_FIRST_WORD else "FAIL",
            f"first word {w.hex(' ')} (a RadioFoundry image starts 80 c0 20 70"
            + ("; 2c 11 01 c0 is the stock vendor word" if w == VENDOR_FIRST_WORD else "") + ")")
    rep.add("firmware", "PASS" if len(img) <= APP_LIMIT else "FAIL",
            f"image fits below the codec slot: {len(img):,} of {APP_LIMIT:,} bytes")
    for s, what in ((b"RadioFoundry", "RadioFoundry identity string"), (RF_PIN.encode(), f"pinned revision {RF_PIN}")):
        rep.add("firmware", "PASS" if s in img else "FAIL", f"{what} present in the image")
    # The image carries two feature lists: the "on" list starts with FM, the "off" list follows it.
    lists = [x.decode().split(",") for x in re.findall(rb"[A-Z0-9_]{2,}(?:,[A-Z0-9_]{2,}){5,}", img)]
    on = [x for x in lists if x[0] == "FM"]
    off = [x for x in lists if x[0] != "FM"]
    if rxtx or rf_locked:
        rep.add("firmware", "PASS" if on and off else "FAIL", "the image carries its feature lists (on and off)")
    else:
        ok = (on and off and "M17_VOICE" in off[0] and "M17_STATIC_CODEC" in off[0]
              and "M17_VOICE" not in on[0])
        rep.add("firmware", "PASS" if ok else "FAIL",
                "the image's own feature lists put M17_VOICE and M17_STATIC_CODEC in the off list (no on-radio Codec 2)")

    flags_p = os.path.join(fw, "flags")
    if os.path.isfile(flags_p):
        fl = parse_flags(open(flags_p, encoding="utf-8", errors="replace").read())
        if '-DRFOUNDRY_BOARD_ID=\\"dm32\\"' in open(flags_p, encoding="utf-8", errors="replace").read():
            rep.add("profile", "PASS", "board ID is dm32")
        else:
            rep.add("profile", "FAIL", "board ID dm32 not found in the build flags")
        want, kind = ((RF_LOCKED, "receive-only, transmitter locked") if rf_locked else (RXTX, "RX+TX (TX guard)") if rxtx
                      else (RX_ONLY, "RX-only"))
        wrong = {k: fl.get(k) for k, v in want.items() if fl.get(k) != v}
        rep.add("profile", "PASS" if not wrong else "FAIL",
                f"{kind} build switches: " + (", ".join(f"{k}={v}" for k, v in want.items()) if not wrong
                                              else "wrong: " + ", ".join(f"{k}={v}" for k, v in wrong.items())))
        if rxtx and fl.get("M17LINK_RX_ONLY") == "1":
            rep.add("profile", "FAIL", "--rxtx given, but this is an RX-only build (M17LINK_RX_ONLY=1)")
        if rxtx and fl.get("M17LINK_RF_LOCK") == "1":
            rep.add("profile", "FAIL", "--rxtx given, but the transmitter of this build is locked (M17LINK_RF_LOCK=1): use --rf-locked")
        if rf_locked:
            tx = [k for k in ("M17LINK_HD_TX", "M17LINK_DATAONLY") if fl.get(k, "0") != "0"]
            rep.add("profile", "FAIL" if tx else "PASS", "no transmit feature is switched on" + (": " + ", ".join(tx) if tx else ""))
        off_needed = [k for k in MUST_BE_ON if fl.get(k) != "1"]
        rep.add("profile", "PASS" if not off_needed else "FAIL",
                f"required features on ({len(MUST_BE_ON)})" if not off_needed else "required features missing: " + ", ".join(off_needed))
    else:
        rep.add("profile", "FAIL", "build flags file is missing: cannot prove the build switches")

    map_p = os.path.join(fw, "rfoundry_dm32.map")
    if not os.path.isfile(map_p):
        rep.add("profile", "FAIL", "linker map is missing: cannot prove the TX path is compiled out")
        return
    mp = live_map(open(map_p, encoding="utf-8", errors="replace").read())
    if not mp:
        rep.add("profile", "FAIL", "the linker map has no 'Linker script and memory map' part")
        return
    t = re.search(r"^ \.text\.tx\s+0x[0-9a-f]+\s+0x([0-9a-f]+)\s+\S*radio_dm32\.o", mp, re.M)
    if rf_locked:
        check_rf_locked_map(rep, mp, t)
        return
    if rxtx:
        check_rxtx_map(rep, mp, t)
        return
    rep.add("profile", "PASS" if t and int(t.group(1), 16) <= 4 else "FAIL",
            "radio TX entry is a stub (.text.tx " + (f"0x{t.group(1)} bytes" if t else "not found") + "; RX-only is 0x4)")
    live_send = re.search(r"^ \.text\.radio_req_m17_packet_send\b", mp, re.M)
    rep.add("profile", "FAIL" if live_send else "PASS",
            "no M17 packet-send code is linked" + (" (found in the live part of the map)" if live_send else ""))
    rep.add("profile", "PASS" if re.search(r"^ \.text\.hostlink_", mp, re.M) else "FAIL", "host link (KISS TNC) code is linked")
    rep.add("profile", "FAIL" if "core/stubentry/" in mp else "PASS",
            "no RAM-stub entry from the debug link (CONFIG_STUB_ENTRY off)")
    rep.add("profile", "FAIL" if "third_party/c2fx" in mp or "c2fx/" in mp else "PASS",
            "no c2fx object in the image (on-radio Codec 2 port; its table licence is unresolved)")


def linked(mp, name):
    """Functions of the image that match, in whatever section and under whatever suffix the compiler put them."""
    return sorted(set(re.findall(r"^ \.(?:text|ramfunc|hot|cold)[\w.]*?\.(%s)(?:\.(?:constprop|isra|part|cold)[\w.]*)?(?=\s)" % name, mp, re.M)))


def check_rf_locked_map(rep, mp, t):
    """A receive-only image with its transmitter locked. Transmit code of the protocol layers may be in it; the way to the antenna may not."""
    size = int(t.group(1), 16) if t else None
    rep.add("profile", "PASS" if size == 4 else "FAIL", "the board's transmit entry is the 4-byte stub"
            + ("" if size == 4 else f": .text.tx is {size} bytes, THIS IMAGE MAY TRANSMIT" if size else ": .text.tx not found"))
    found = [x for n in RF_LOCKED_NOT_LINKED for x in linked(mp, n)]
    rep.add("profile", "FAIL" if found else "PASS", f"nothing that starts, feeds or drives the transmitter is linked ({len(RF_LOCKED_NOT_LINKED)} names)"
            + (": found " + ", ".join(found) if found else ""))
    missing = [n for n in RF_LOCKED_GUARD if not linked(mp, n)]
    rep.add("profile", "FAIL" if missing else "PASS", "TX inhibit is linked and cannot be cleared from outside" + (": missing " + ", ".join(missing) if missing else ""))
    rep.add("profile", "PASS" if re.search(r"^ \.text\.hostlink_", mp, re.M) else "FAIL", "host link (KISS TNC) code is linked")
    rep.add("profile", "FAIL" if "core/stubentry/" in mp else "PASS", "no RAM-stub entry from the debug link (CONFIG_STUB_ENTRY off)")
    c2 = "third_party/c2fx" in mp or "c2fx/" in mp
    rep.add("licence", "WARN" if c2 else "PASS", "c2fx (on-radio Codec 2) is linked: its table licence is unresolved, so this image is for the operator's own"
            " local build only and must not be redistributed" if c2 else "no c2fx object in the image", False)
    if linked(mp, r"imbe_\w+"):
        rep.add("licence", "WARN", "IMBE is linked: its licence review is open. Research only; the image must not be redistributed", False)


def check_rxtx_map(rep, mp, t):
    """An RX+TX image: it can key, so every host TX path must go through the TX guard."""
    rep.add("profile", "PASS" if t and int(t.group(1), 16) > 4 else "FAIL",
            "radio TX entry is the real one (.text.tx " + (f"0x{t.group(1)} bytes" if t else "not found") + ")")
    missing = [f for f in RXTX_GUARD_FUNCS if not re.search(r"^ \.text\.%s\b" % f, mp, re.M)]
    rep.add("profile", "PASS" if not missing else "FAIL",
            "TX guard linked (operator's Remote TX permission, injected-input hold, TX-inhibit keep)"
            + ("" if not missing else ": missing " + ", ".join(missing)))
    rep.add("profile", "PASS" if re.search(r"^ \.text\.hostlink_", mp, re.M) else "FAIL", "host link (KISS TNC) code is linked")
    rep.add("profile", "FAIL" if "core/stubentry/" in mp else "PASS",
            "no RAM-stub entry from the debug link (CONFIG_STUB_ENTRY off)")
    c2 = "third_party/c2fx" in mp or "c2fx/" in mp
    rep.add("licence", "WARN" if c2 else "PASS",
            "c2fx (on-radio Codec 2) is linked: its table licence is unresolved, so this image is for the operator's own"
            " local build only and must not be redistributed" if c2 else "no c2fx object in the image", False)
    rep.add("scope", "INFO", "RX+TX image: physical tests start with reception only; transmission needs its own"
            " approval, a dummy load and an isolated lab (docs/release/RXTX_OPERATOR_TEST_PLAN.md)", False)


# ---- Stock file, backups, identity -----------------------------------------------------------------
def check_stock(rep, path, progmem=None):
    if not path or not os.path.isfile(path):
        rep.add("stock", "SKIP", f"stock file {STOCK_NAME} not found" + (f" at {path}" if path else "")
                + " (needed for the codec merge and for return to stock)")
        return None
    d = read(path)
    h = sha(d)
    if h.startswith(GENERIC_049_SHA256_PREFIX):
        rep.add("stock", "FAIL", "this is the generic DM32.01.01.049.bin; this radio needs DM32_NRF_049_20251017.bin")
        return None
    rep.add("stock", "PASS" if h == STOCK_SHA256 else "FAIL", f"stock SHA-256 {h[:16]}... (expected {STOCK_SHA256[:16]}...)")
    rep.add("stock", "PASS" if len(d) == STOCK_SIZE else "FAIL", f"stock size {len(d):,} bytes (expected {STOCK_SIZE:,})")
    rep.add("stock", "PASS" if d[:9] == STOCK_HEADER else "FAIL", "stock header BFUV32-V2")
    app = d[256:]
    found = [o for o in NRF049_CODE_WINDOWS if sha(app[o - APP_BASE:o - APP_BASE + CODE_LEN]) == NRF049_CODE_SHA256]
    rep.add("stock", "PASS" if found else "FAIL", "stock file holds the DM32.NRF.01.049 codec code window")
    if progmem is not None:
        same = progmem[APP_BASE:APP_BASE + len(app)] == app
        rep.add("backup", "PASS" if same else "WARN",
                "backed-up program flash equals the stock file from 0xC000" if same else
                "backed-up program flash differs from the stock file (the backup was not taken on stock firmware?)", False)
    return d


def check_backup(rep, bdir):
    if not bdir or not os.path.isdir(bdir):
        rep.add("backup", "SKIP", f"backup folder not found{': ' + bdir if bdir else ''} (needed: read1, read2, cal_page.bin, SHA256SUMS.txt)")
        return None
    files = {k: os.path.join(bdir, *k.split("/")) for k in
             ("read1/progmem.bin", "read1/q128.bin", "read2/progmem.bin", "read2/q128.bin", "cal_page.bin")}
    miss = [k for k, p in files.items() if not os.path.isfile(p)]
    if miss:
        rep.add("backup", "FAIL", "missing backup files: " + ", ".join(miss))
        return None
    hashes = {k: sha256_file(p) for k, p in files.items()}
    sizes = {k: os.path.getsize(p) for k, p in files.items()}
    for k, want in (("read1/progmem.bin", PROGMEM_SIZE), ("read2/progmem.bin", PROGMEM_SIZE),
                    ("read1/q128.bin", DATAFLASH_SIZE), ("read2/q128.bin", DATAFLASH_SIZE), ("cal_page.bin", PAGE)):
        rep.add("backup", "PASS" if sizes[k] == want else "FAIL", f"{k}: {sizes[k]:,} bytes (expected {want:,})")
    for a, b in (("read1/progmem.bin", "read2/progmem.bin"), ("read1/q128.bin", "read2/q128.bin")):
        rep.add("backup", "PASS" if hashes[a] == hashes[b] else "FAIL", f"{a} and {b} are identical")
    sums = os.path.join(bdir, "SHA256SUMS.txt")
    if os.path.isfile(sums):
        listed = {}
        for line in open(sums, encoding="utf-8-sig", errors="replace"):
            m = re.match(r"^\s*([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", line)
            if m:
                listed[os.path.normcase(m.group(2).replace("\\", "/").split("/backup/")[-1])] = m.group(1).lower()
        bad = []
        for k, h in hashes.items():
            hit = [v for name, v in listed.items() if name.endswith(os.path.normcase(k))]
            if not hit or hit[0] != h:
                bad.append(k)
        rep.add("backup", "PASS" if not bad else "FAIL",
                "backup SHA256SUMS.txt matches all five files" if not bad else "SHA256SUMS.txt missing or different for: " + ", ".join(bad))
    else:
        rep.add("backup", "FAIL", "backup SHA256SUMS.txt is missing")
    pm = read(files["read1/progmem.bin"])
    codec = [o for o in NRF049_CODE_WINDOWS if sha(pm[o:o + CODE_LEN]) == NRF049_CODE_SHA256]
    rep.add("backup", "PASS" if codec else "FAIL", "program-flash backup holds the DM32.NRF.01.049 codec window")
    q = read(files["read1/q128.bin"])
    pages = [a for a in range(CAL_FIRST, CAL_END, PAGE) if q[a + PAGE - 1] == CAL_ID]
    rep.add("calibration", "PASS" if pages == [CAL_EXPECTED] else "FAIL",
            "exactly one calibration page, at 0x%06X" % CAL_EXPECTED if pages == [CAL_EXPECTED] else
            "calibration pages found at: " + (", ".join("0x%06X" % a for a in pages) or "none") + " (expected only 0x0B3000)")
    if pages:
        page = q[pages[0]:pages[0] + PAGE]
        rep.add("calibration", "PASS" if page[:8] == CAL_HEADER else "FAIL", "calibration page header 00 40 00 47 ff ff ff ff")
        rep.add("calibration", "PASS" if read(files["cal_page.bin"]) == page else "FAIL",
                "cal_page.bin equals the page in the data-flash backup")
    return pm


def check_identity(rep, path):
    if not os.path.isfile(path):
        rep.add("identity", "FAIL", f"recorded identity file missing: {path}")
        return
    ident = json.load(open(path, encoding="utf-8"))
    checks = [("model", "DM-32UV"), ("original_firmware", "DM32.NRF.01.049"), ("rf_section_revision", "A"),
              ("program_flash_jedec", "C8 40 14"), ("data_flash_jedec", "85 20 18"),
              ("stock_file", STOCK_NAME), ("stock_sha256", STOCK_SHA256), ("calibration_page", "0x0B3000")]
    bad = [k for k, v in checks if str(ident.get(k, "")).upper() != v.upper()]
    rep.add("identity", "PASS" if not bad else "FAIL",
            "recorded radio identity is consistent" if not bad else "identity record disagrees on: " + ", ".join(bad))
    if ident.get("installed_firmware_confirmed") is not True:
        rep.add("identity", "WARN", "the firmware now on the radio is not confirmed; run the read-only ID stage or ask the operator", False)


def check_merged(rep, path):
    if not path:
        rep.add("codec", "INFO", "no merged image given (--merged); the stock-codec merge is checked when one is made", False)
        return
    d = read(path)
    s = CODEC_SLOT - APP_BASE + SLOT_HEADER
    code_ok = sha(d[s:s + CODE_LEN]) == NRF049_CODE_SHA256
    tab_ok = sha(d[s + CODE_LEN:s + CODE_LEN + TABLES_LEN]) == NRF049_TABLES_SHA256
    rep.add("codec", "PASS" if code_ok else "FAIL", "merged image: stock codec code at slot 0xE8000 is the NRF-049 one")
    rep.add("codec", "PASS" if tab_ok else "FAIL", "merged image: codec tables are the NRF-049 ones")
    rep.add("codec", "INFO", "the codec bytes come from your own stock file and stay on your PC; never publish a merged image", False)


def check_readback(rep, path, merged_path, progmem):
    """After an install: a read-only program-flash read (stubtool --progmem) against what was meant to be written."""
    if not path:
        return
    rb = read(path)
    rep.add("readback", "PASS" if len(rb) == PROGMEM_SIZE else "FAIL", f"read-back size {len(rb):,} bytes")
    if progmem is not None:
        rep.add("readback", "PASS" if rb[:APP_BASE] == progmem[:APP_BASE] else "FAIL",
                "bootloader 0x0000-0xBFFF unchanged from the backup")
    else:
        rep.add("readback", "SKIP", "no backup to compare the bootloader with")
    if merged_path:
        m = read(merged_path)
        same = rb[APP_BASE:APP_BASE + len(m)] == m
        rep.add("readback", "PASS" if same else "FAIL",
                f"program flash from 0xC000 equals the merged image ({len(m):,} bytes)")
        tail = rb[APP_BASE + len(m):]
        rep.add("readback", "INFO", f"after the image: {len(tail):,} bytes, "
                + ("all 0xFF" if tail.count(0xFF) == len(tail) else "not all 0xFF (left as they were)"), False)
    else:
        rep.add("readback", "FAIL", "--readback needs --merged (the image that was written)")


def check_docs(rep, release, kit, release_only=False):
    root = release or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    need = ["docs/release/OPERATOR_VALIDATION.md", "docs/hardware/RECOVERY.md",
            "docs/hardware/DM32_TRUNKING_KNOWLEDGE_TRANSFER.md"]
    miss = [n for n in need if not os.path.isfile(os.path.join(root, *n.split("/")))]
    rep.add("recovery", "PASS" if not miss else "FAIL",
            "recovery and operator documents present" if not miss else "missing: " + ", ".join(miss))
    if kit:
        names = ["Restore-Dm32Stock.ps1", "dm32-stubtool.py"]
        found = {n: False for n in names}
        for dp, _, fs in os.walk(kit):
            for n in names:
                found[n] = found[n] or n in fs
        miss = [n for n, ok in found.items() if not ok]
        rep.add("recovery", "PASS" if not miss else "FAIL",
                "DM32-Trunking recovery tools found" if not miss else "not found in the kit: " + ", ".join(miss))
    elif not release_only:
        rep.add("recovery", "SKIP", "DM32-Trunking kit folder not given (--trunking-kit); it holds the tested restore route")


# ---- Optional read-only ID stage -------------------------------------------------------------------
def port_guard(port):
    """Holds the port against the other programs of this computer (contract C3) around a client that knows no lock. This file also runs
    alone, without the SDK: a COM port is still safe, Windows opens it for one program only. Elsewhere nothing is opened."""
    sdk = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "host", "sdk", "python")
    if os.path.isdir(sdk) and sdk not in sys.path:
        sys.path.append(sdk)
    try:
        from m17link.lease import hold_port
    except ImportError:
        if re.fullmatch(r"COM[0-9]{1,3}", port):
            return contextlib.nullcontext()
        raise OSError(f"{port} was not opened: without the M17Link SDK beside this tool nobody can tell whether another program has it") from None
    return hold_port(port, "diagnostics", os.path.basename(__file__))


def read_only_id(rep, a):
    tool = a.rfoundry_debug
    if not a.approve_read_only_id:
        rep.add("device", "FAIL", "--read-only-id needs --approve-read-only-id as well")
        return
    print("\nREAD-ONLY DEVICE ID STAGE\n"
          f"  port {a.port}; commands: {', '.join(READ_ONLY_COMMANDS)} (RadioFoundry debug link)\n"
          "  It does not write, flash, change settings or transmit. If the radio runs stock firmware it simply\n"
          "  does not answer. Power the radio on normally (no key held), cable in, then type READ ONLY:")
    if input("> ").strip() != "READ ONLY":
        rep.add("device", "SKIP", "read-only ID stage cancelled by the operator", False)
        return
    if not tool or not os.path.isfile(tool):
        rep.add("device", "FAIL", f"rfoundry_debug.py not found: {tool}")
        return
    out = {}
    held = contextlib.ExitStack()
    try:
        lock = held.enter_context(port_guard(a.port))
    except Exception as e:                       # another program has it, or nobody can tell
        rep.add("device", "FAIL", f"nothing was sent: {e}")
        return
    # the client inherits the port's locks: they last as long as it writes, also if this program is killed (S8-55)
    fds = getattr(lock, "fds", ()) if os.name == "posix" else ()
    with held:
        for cmd in READ_ONLY_COMMANDS:
            assert cmd in READ_ONLY_COMMANDS
            try:
                p = subprocess.run([sys.executable, tool, "--port", a.port, cmd], capture_output=True, text=True, timeout=20,
                                   pass_fds=fds)
                out[cmd] = (p.returncode, (p.stdout + p.stderr).strip())
            except subprocess.TimeoutExpired:
                out[cmd] = (124, "timed out")
    rc, ver = out["version"]
    if rc != 0:
        rep.add("device", "WARN", "the radio did not answer on the debug link (stock firmware, wrong port, or cable)", False)
        return
    rep.add("device", "INFO", "version: " + " | ".join(ver.splitlines()[:3]), False)
    rep.add("device", "PASS" if RF_PIN in ver and "M17_VOICE" in ver else "WARN",
            "the radio runs this M17Link RX-only build" if RF_PIN in ver and "M17_VOICE" in ver else
            "the radio runs a RadioFoundry build, but not this M17Link one (expected before install)", False)
    rc, diag = out["diag"]
    for key in ("flash", "cal", "rf"):
        m = re.search(r"\b%s\s+(\S+)" % key, diag)
        if m:
            rep.add("device", "INFO", f"diag {key} {m.group(1)}", False)


# ---- Main ------------------------------------------------------------------------------------------
def main(argv=None):
    win = os.name == "nt"
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--release", help="the unpacked Alpha release folder (has RELEASE_MANIFEST.json)")
    ap.add_argument("--firmware", help="a firmware folder (rfoundry_dm32.bin, .map, flags) instead of a release")
    ap.add_argument("--backup", default=r"C:\dm32\backup" if win else None)
    ap.add_argument("--stock", default=r"C:\dm32\stock\%s" % STOCK_NAME if win else None)
    ap.add_argument("--identity", help="recorded identity JSON (default: docs/hardware/dm32_identity.json)")
    ap.add_argument("--merged", help="an image after the stock-codec merge, to check the codec slot")
    ap.add_argument("--readback", help="after an install: a 1 MB program-flash read, compared with --merged and the backup")
    ap.add_argument("--trunking-kit", help="folder of the DM32-Trunking install kit (recovery tools)")
    ap.add_argument("--json", help="also write the report as JSON to this file")
    ap.add_argument("--release-only", action="store_true",
                    help="check only the release files (CI, or before the backups are at hand); never a hardware GO")
    ap.add_argument("--rxtx", action="store_true",
                    help="the image is an RX+TX profile (m17link-daily, m17link-experimental): check the TX guard instead"
                         " of the RX-only proofs")
    ap.add_argument("--rf-locked", action="store_true",
                    help="the image is receive-only by a locked transmitter (m17link-fp3-hd-lab): prove the lock on the flags and the map")
    ap.add_argument("--read-only-id", action="store_true", help="optional: ask the radio who it is (read only)")
    ap.add_argument("--approve-read-only-id", action="store_true", help="separate approval for --read-only-id")
    ap.add_argument("--port", default="COM4")
    ap.add_argument("--rfoundry-debug", default=r"C:\dm32\RadioFoundry\tools\rfoundry_debug.py" if win else None)
    a = ap.parse_args(argv)
    if not a.release and not a.firmware:
        ap.error("give --release or --firmware")
    if a.rxtx and a.rf_locked:
        ap.error("--rxtx and --rf-locked: an image is one or the other")
    if a.json and a.backup and os.path.abspath(a.json).startswith(os.path.abspath(a.backup)):
        ap.error("write the report outside the backup folder")

    rep = Report()
    fw = a.firmware or (find_firmware(a.release) if a.release else None)
    if a.release:
        check_sums(rep, a.release)
        check_manifest(rep, a.release, fw)
    if fw:
        check_image(rep, fw, a.rxtx, a.rf_locked)
    else:
        rep.add("firmware", "FAIL", "no firmware folder (firmware/<profile>/rfoundry_dm32.bin) found")
    pm = None
    if a.release_only:
        rep.add("scope", "INFO", "release-only run: backups, stock file and radio not checked; this is not a hardware GO", False)
    else:
        pm = check_backup(rep, a.backup)
        check_stock(rep, a.stock, pm)
    root = a.release or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    check_identity(rep, a.identity or os.path.join(root, "docs", "hardware", "dm32_identity.json"))
    check_merged(rep, a.merged)
    check_readback(rep, a.readback, a.merged, pm)
    check_docs(rep, a.release, a.trunking_kit if not a.release_only else None, a.release_only)
    if a.read_only_id:
        read_only_id(rep, a)

    verdict, bad = rep.verdict()
    print("\nM17Link preflight (offline; nothing was written, flashed or transmitted)\n")
    for i in rep.items:
        print(f"  [{i['status']:4}] {i['area']:11} {i['check']}")
    label = verdict + (" (release files only; hardware side not checked)" if a.release_only else "")
    print(f"\nRESULT: {label}")
    if bad:
        print("Fix these first:")
        for i in bad:
            print(f"  - {i['area']}: {i['check']}")
    else:
        if not a.release_only:
            print("All checks passed. This is not an install approval: the next step is gate HW2 in docs/release/OPERATOR_VALIDATION.md.")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"result": verdict, "scope": "release-only" if a.release_only else "full",
                       "items": rep.items}, f, indent=1)
    return 0 if verdict == "GO" else 1


if __name__ == "__main__":
    sys.exit(main())
