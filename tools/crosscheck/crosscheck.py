#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Cross-check M17Link against SP5WWP's M17_Implementations (GPL-2.0), run as separate processes.

Nothing GPL is linked, copied or imported: this script only starts the other project's command-line tools and
compares what they print with what ours decodes. Their tools are built by the operator from a pinned commit
(docs/development/CROSSCHECK.md).

  crosscheck.py --ours build/tools/cli/m17link --sp5wwp DIR [--work DIR]

  DIR is M17_Implementations/SP5WWP (needs m17-coder/m17-coder-sym and m17-decoder/m17-decoder-sym).

Checks (synthetic symbols, no RF, no radio):
  A. ours -> theirs: `m17link gen --mode stream` symbols, converted int8 -> float32, into m17-decoder-sym -c.
     Their decoder must print our SRC/DST and every 16-byte payload in order.
  B. theirs -> ours: m17-coder-sym encodes an LSF + payloads we choose; their float32 symbols, converted to int8,
     are decoded by `m17link decode --format sym`. Our LSF (callsigns, type) and payloads must match.
Exit 0 only if both pass.
"""
import argparse
import json
import os
import re
import struct
import subprocess
import sys
import tempfile

SRC, DST = "N0CALL", "@ALL"


def run(cmd, data=None, timeout=60):
    p = subprocess.run(cmd, input=data, capture_output=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def int8_to_f32(raw):
    return struct.pack("<%df" % len(raw), *[float(v) for v in struct.unpack("%db" % len(raw), raw)])


def f32_to_int8(raw):
    n = len(raw) // 4
    out = []
    for v in struct.unpack("<%df" % n, raw[:n * 4]):
        out.append(max(-3, min(3, int(round(v)))))
    return struct.pack("%db" % n, *out)


def addr_bytes(call):
    """M17 base-40 address, 6 bytes big-endian (the spec's encoding; written here, not taken from either project)."""
    if call == "@ALL":
        return b"\xff" * 6
    cs = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/."
    v = 0
    for ch in reversed(call):
        v = v * 40 + cs.index(ch)
    return v.to_bytes(6, "big")


def check_a(ours, sp, work, frames=8):
    sym = os.path.join(work, "a.sym")
    rc, _, err = run([ours, "gen", "--mode", "stream", "--src", SRC, "--dst", DST, "--frames", str(frames),
                      "--out", sym, "--format", "sym"])
    if rc:
        return False, "our gen failed: " + err.decode(errors="replace")
    _, js, _ = run([ours, "decode", "--in", sym, "--format", "sym", "--json", "-"])
    want = [json.loads(l)["payload"].upper() for l in js.decode().splitlines()
            if l.startswith("{") and '"event":"stream"' in l]
    with open(sym, "rb") as f:
        f32 = int8_to_f32(f.read())
    rc, out, err = run([os.path.join(sp, "m17-decoder", "m17-decoder-sym"), "-c", "-v"], f32)
    text = out.decode(errors="replace")
    got = re.findall(r"PLD: ([0-9A-F]{32})", text)
    calls = re.search(r"DST: *(\S+) +SRC: *(\S+)", text)
    ok = got == want and calls is not None and calls.group(1) == DST and calls.group(2) == SRC
    return ok, "their decoder: %d/%d payloads match, callsigns %s" % (
        sum(a == b for a, b in zip(got, want)), len(want), calls.groups() if calls else "not printed")


def check_b(ours, sp, work, frames=8):
    lsf_head = addr_bytes(DST) + addr_bytes(SRC) + struct.pack(">H", 0x0003) + bytes(14)  # stream, data, CAN 0
    payloads = [bytes([(16 * i + k) & 0xFF for k in range(16)]) for i in range(frames)]
    feed = b"".join(lsf_head + p for p in payloads)
    rc, f32, err = run([os.path.join(sp, "m17-coder", "m17-coder-sym")], feed)
    if not f32:
        return False, "their coder produced nothing: " + err.decode(errors="replace")
    sym = os.path.join(work, "b.sym")
    with open(sym, "wb") as f:
        f.write(f32_to_int8(f32))
    _, js, _ = run([ours, "decode", "--in", sym, "--format", "sym", "--json", "-"])
    ev = [json.loads(l) for l in js.decode().splitlines() if l.startswith("{")]
    lsf = next((e for e in ev if e["event"] == "lsf" and e.get("crc_ok")), None)
    got = [bytes.fromhex(e["payload"]) for e in ev if e["event"] == "stream"]
    # their coder may repeat the last chunk or add frames at the end of input; compare the ones we sent
    ok = lsf is not None and lsf["src"] == SRC and lsf["dst"] == DST and got[:frames] == payloads
    return ok, "our decoder: LSF %s, %d/%d payloads match" % (
        "%s->%s" % (lsf["src"], lsf["dst"]) if lsf else "not decoded",
        sum(a == b for a, b in zip(got, payloads)), frames)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ours", required=True)
    ap.add_argument("--sp5wwp", required=True)
    ap.add_argument("--work")
    a = ap.parse_args()
    work = a.work or tempfile.mkdtemp(prefix="m17xc-")
    ok_all = True
    for name, fn in (("A ours->theirs", check_a), ("B theirs->ours", check_b)):
        try:
            ok, msg = fn(a.ours, a.sp5wwp, work)
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError) as e:
            ok, msg = False, "error: %s" % e
        print("%s: %s  (%s)" % (name, "PASS" if ok else "FAIL", msg))
        ok_all &= ok
    print("SIMULATION only: synthetic symbols, no RF, no hardware.")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
