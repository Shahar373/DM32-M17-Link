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
  C. theirs -> ours (packet, analyzer): m17-packet-encode (SMS) baseband, fed to tools/analyzer/m17analyze.py as
     48 kHz baseband and, FM-modulated by numpy here (not by our core), as 240 kS/s IQ 25 kHz off centre with noise.
     Callsigns, CAN, text and the packet CRC must match.
  D. ours -> theirs (packet): `m17link gen --mode packet` symbols into m17-packet-decode -c.
     Their decoder must report our text and matching LSF and payload CRCs.
Exit 0 only if every check passes.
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


def check_c(ours, sp, work):
    import numpy as np
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "analyzer"))
    import m17analyze
    text = "shalom from SP5WWP"
    s16 = os.path.join(work, "c.s16")
    rc, _, err = run([os.path.join(sp, "m17-packet", "m17-packet-encode"), "-S", "AB1CD", "-D", "N0CALL", "-C", "3",
                      "-T", text, "-r", "-o", s16])
    if rc or not os.path.exists(s16):
        return False, "their packet encoder failed: " + err.decode(errors="replace")[-200:]
    # their raw output: int16, 10 samples per symbol (48 kHz), +7168 for the +1 symbol (800 Hz deviation)
    bb = np.fromfile(s16, "<i2").astype(np.float32) * (800.0 / 7168.0)
    pad = np.zeros(4800, np.float32)
    bb = np.concatenate([pad, bb, pad])
    rf = os.path.join(work, "c.rf32")
    bb.tofile(rf)
    fs, off = 240000.0, 25000.0
    up = np.convolve(np.repeat(bb, 5), np.ones(5) / 5, "same")
    iq = np.exp(1j * np.cumsum(2 * np.pi * (up + off) / fs))
    rng = np.random.default_rng(1)
    iq = iq + 0.05 * (rng.normal(size=len(iq)) + 1j * rng.normal(size=len(iq)))
    cf = os.path.join(work, "c.cf32")
    iq.astype(np.complex64).tofile(cf)
    res = []
    for path, kw in ((rf, {"datatype": "rf32_le", "rate": 48000.0}),
                     (cf, {"datatype": "cf32_le", "rate": fs, "tune": off})):
        r = m17analyze.analyze(path, **kw)
        t = r["transmissions"]
        res.append(len(t) == 1 and (t[0]["src"], t[0]["dst"], t[0]["can"], t[0]["text"], t[0]["packet_crc_fail"],
                                    t[0]["packets"]) == ("AB1CD", "N0CALL", 3, text, 0, 1))
    return all(res), "our analyzer: baseband %s, IQ (+25 kHz, noise) %s" % tuple("match" if x else "MISMATCH"
                                                                                 for x in res)


def check_d(ours, sp, work):
    text = "shalom from M17Link"
    sym = os.path.join(work, "d.sym")
    rc, _, err = run([ours, "gen", "--mode", "packet", "--text", text, "--src", SRC, "--dst", "AB1CD",
                      "--format", "sym", "--out", sym])
    if rc:
        return False, "our gen failed: " + err.decode(errors="replace")
    with open(sym, "rb") as f:
        f32 = int8_to_f32(f.read())
    _, out, err = run([os.path.join(sp, "m17-packet", "m17-packet-decode"), "-c"], f32)
    t = re.sub(r"\x1b\[[0-9;]*m", "", (out + err).decode(errors="replace"))
    got = re.search(r"Text: (.*)", t)
    crcs = re.findall(r"CRC: *match", t)
    calls = SRC in t and "AB1CD" in t
    ok = got is not None and got.group(1).strip() == text and len(crcs) >= 2 and calls
    return ok, "their packet decoder: text %s, %d CRC match lines, callsigns %s" % (
        repr(got.group(1).strip()) if got else "not printed", len(crcs), "found" if calls else "missing")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ours", required=True)
    ap.add_argument("--sp5wwp", required=True)
    ap.add_argument("--work")
    a = ap.parse_args()
    work = a.work or tempfile.mkdtemp(prefix="m17xc-")
    ok_all = True
    for name, fn in (("A ours->theirs", check_a), ("B theirs->ours", check_b),
                     ("C theirs->ours (packet, analyzer, baseband+IQ)", check_c),
                     ("D ours->theirs (packet)", check_d)):
        try:
            ok, msg = fn(a.ours, a.sp5wwp, work)
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, ImportError) as e:
            ok, msg = False, "error: %s" % e
        print("%s: %s  (%s)" % (name, "PASS" if ok else "FAIL", msg))
        ok_all &= ok
    print("SIMULATION only: synthetic symbols and baseband, no RF, no hardware.")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
