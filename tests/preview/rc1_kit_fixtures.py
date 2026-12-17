# SPDX-License-Identifier: MIT
"""SYNTHETIC fixtures for the RC1 offline preflight kit: stand-in build folders (image, map, flags, version), an
evidence file naming the stand-in image, and stand-in backups, stock file and merged images. None of it is real
firmware, codec or radio data, and none of it passes the checks that need the real NRF-049 bytes.

    python tests/preview/rc1_kit_fixtures.py OUTDIR      # writes OUTDIR/{preview,lean,evidence.json,...}
"""
import hashlib
import json
import os
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
APP_LOAD = 0x0300C000
GUARD = ("m17link_remote_tx_use", "m17link_remote_tx_grant", "m17link_tx_menu_hold",
         "m17link_inhibit_clear_allowed", "m17link_input_seen")
NETWORK = {"DMR_IP_GATEWAY", "NET_PPP", "NET_HTTP", "NET_WEBCTL", "SNMP", "TFTP", "MDNS"}
MUST_BE_ON = ["FM", "DMR", "DMR_IP_GATEWAY", "M17", "M17_PACKET", "M17LINK_KISS", "HOSTLINK", "AM_RX",
              "BCAST_FM", "GPS", "NET_PPP", "NET_HTTP", "NET_WEBCTL", "SNMP", "TFTP", "MDNS", "CPS_OPENFW",
              "DEBUGLINK", "WATCHDOG"]


def evidence_path():
    return sorted(p for p in (ROOT / "docs/phase27a/data").glob("final_build_*.json")
                  if not p.name.endswith("_kit_check.json"))[-1]


def build_dir(d, seed, size, ident):
    """A stand-in RX+TX Lean-like build: passes the preflight's firmware/profile checks except the network list."""
    d = pathlib.Path(d)
    d.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(seed)
    head = (b"\x80\xc0\x20\x70SYNTHETIC RadioFoundry 56417e3e\0"
            b"FM,DMR,M17,M17_PACKET,M17LINK_KISS,HOSTLINK,GPS\0AIR_RAW,HOTSPOT,STUB_ENTRY,NET_PPP,SNMP,TFTP\0")
    img = head + bytes(rnd.getrandbits(8) for _ in range(size - len(head)))
    (d / "rfoundry_dm32.bin").write_bytes(img)
    on = [f for f in MUST_BE_ON if f not in NETWORK]
    flags = ['-DRFOUNDRY_BOARD_ID=\\"dm32\\"'] + [f"-DCONFIG_{f}=1" for f in on] + \
        ["-DCONFIG_M17LINK_TX_GUARD=1", "-DCONFIG_STUB_ENTRY=0", "-DCONFIG_AIR_RAW=0", "-DCONFIG_HOTSPOT=0"]
    (d / "flags").write_text(" ".join(flags) + "\n", encoding="utf-8")
    lines = ["Archive member included (SYNTHETIC)", "", "Linker script and memory map", "",
             " .text.tx       0x03010000      0x29c build/synthetic/boards/dm32/radio_dm32.o"]
    lines += [f" .text.{g}\n                0x03011000       0x40 build/synthetic/m17link/guard.o" for g in GUARD]
    lines += [" .text.hostlink_init\n                0x03012000       0x40 build/synthetic/hostlink.o",
              f"                0x{APP_LOAD + size:08x}                __image_end = (__data_load + SIZEOF (.data))"]
    (d / "rfoundry_dm32.map").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (d / "version").write_text(ident + "\n", encoding="utf-8")
    (d / "build_info").write_text("custom SYNTHETIC\n", encoding="utf-8")
    return img


def make(out):
    out = pathlib.Path(out)
    ev = json.loads(evidence_path().read_text(encoding="utf-8"))
    bi = dict(kv.split("=", 1) for kv in ev["build"]["build_identity"].split())
    ident = f"56417e3e-dirty  {bi['RFOUNDRY_GIT_TIME']} {bi['BUILD_SOURCE']} {bi['BUILD_SOURCE_REPO']}"
    img = build_dir(out / "preview", 1, 200_000, ident)
    build_dir(out / "lean", 2, 180_000, ident)
    ev["image"] = dict(ev["image"], sha256=hashlib.sha256(img).hexdigest(), bytes=len(img))
    ev["evidence"] = "SYNTHETIC (test fixture; not a build)"
    (out / "evidence.json").write_text(json.dumps(ev, indent=1), encoding="utf-8")
    (out / ev["image"]["file_name"]).write_bytes(img)
    return out, img, ev


def backup(d, seed=3):
    """Stand-in backups: two identical reads, one calibration-shaped page at 0x0B3000, SHA256SUMS.txt."""
    d = pathlib.Path(d)
    rnd = random.Random(seed)
    pm = bytes(rnd.getrandbits(8) for _ in range(1 << 20))
    q = bytearray(b"\xff" * (16 << 20))
    page = bytearray(b"\x00" * 0x1000)
    page[:8] = bytes.fromhex("00400047FFFFFFFF")
    page[-1] = 2
    q[0x0B3000:0x0B4000] = page
    for r in ("read1", "read2"):
        (d / r).mkdir(parents=True, exist_ok=True)
        (d / r / "progmem.bin").write_bytes(pm)
        (d / r / "q128.bin").write_bytes(bytes(q))
    (d / "cal_page.bin").write_bytes(bytes(page))
    names = ["read1/progmem.bin", "read1/q128.bin", "read2/progmem.bin", "read2/q128.bin", "cal_page.bin"]
    (d / "SHA256SUMS.txt").write_text("".join(
        f"{hashlib.sha256((d / n).read_bytes()).hexdigest()}  {n}\n" for n in names), encoding="utf-8")
    return pm


def merged(app, seed=4, slot_len=95_748):
    rnd = random.Random(seed)
    return app + b"\xff" * (0xDC000 - len(app)) + bytes(rnd.getrandbits(8) for _ in range(slot_len))


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):     # a path with Hebrew letters must not stop a cp1252 console
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(errors="backslashreplace")
    o, _, e = make(sys.argv[1])
    print(f"SYNTHETIC fixtures in {o}: image {e['image']['sha256']}")
