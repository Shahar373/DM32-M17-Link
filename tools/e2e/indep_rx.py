#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Independent M17 receiver for the end-to-end test (SIMULATION only).

IQ (complex64) -> FM demodulator and RRC matched filter written here with numpy, without M17Link Core ->
float symbols -> SP5WWP's m17-decoder-sym (stream) or m17-packet-decode (packet), run as separate processes
(GPL-2.0: never linked or imported, only executed). Prints, for the harness (tests/e2e/m17l_e2e.c):

  FRAME <fn> <32 hex>                         one stream frame (frame number, 16-byte payload)
  PACKET <hex>                                one packet: type byte + data + CRC-16

  indep_rx.py --sp5wwp DIR --mode stream|packet --rate R --offset F FILE.cf32
"""
import argparse
import os
import re
import subprocess
import sys

import numpy as np

SYM_RATE = 4800.0
DEV_PER_UNIT = 800.0       # Hz per symbol unit (+1 -> 800 Hz, +3 -> 2400 Hz)


def rrc(alpha, span, sps):
    """Root-raised-cosine taps (unit energy), from the textbook formula."""
    n = np.arange(-span * sps // 2, span * sps // 2 + 1) / sps
    h = np.zeros(len(n))
    for i, t in enumerate(n):
        if abs(t) < 1e-9:
            h[i] = 1 - alpha + 4 * alpha / np.pi
        elif abs(abs(t) - 1 / (4 * alpha)) < 1e-9:
            h[i] = alpha / np.sqrt(2) * ((1 + 2 / np.pi) * np.sin(np.pi / (4 * alpha)) +
                                          (1 - 2 / np.pi) * np.cos(np.pi / (4 * alpha)))
        else:
            h[i] = (np.sin(np.pi * t * (1 - alpha)) + 4 * alpha * t * np.cos(np.pi * t * (1 + alpha))) / \
                   (np.pi * t * (1 - (4 * alpha * t) ** 2))
    return h / np.sqrt(np.sum(h ** 2))


def demod(iq, rate, offset):
    """IQ -> symbol-rate floats scaled to +-1/+-3."""
    n = np.arange(len(iq))
    x = iq * np.exp(-2j * np.pi * offset / rate * n)
    # channel filter: 12.5 kHz windowed-sinc low-pass
    taps = 129
    k = np.arange(taps) - taps // 2
    lp = np.sinc(2 * 6250.0 / rate * k) * np.hamming(taps)
    x = np.convolve(x, lp / lp.sum(), "same")
    # quadrature discriminator: Hz
    f = np.angle(x[1:] * np.conj(x[:-1])) * rate / (2 * np.pi)
    sps = int(round(rate / SYM_RATE))
    y = np.convolve(f, rrc(0.5, 8, sps), "same")
    # symbol timing: the phase with the most energy at the symbol instants (no clock error in the simulation)
    best = max(range(sps), key=lambda p: np.mean(np.abs(y[p::sps])))
    s = y[best::sps]
    # scale: the outer symbols sit at +-3
    active = np.abs(s) > 0.25 * np.percentile(np.abs(s), 99)
    scale = np.median(np.abs(s[active])[np.abs(s[active]) > np.percentile(np.abs(s[active]), 60)]) / 3.0
    return (s / scale).astype(np.float32)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sp5wwp", required=True, help="M17_Implementations/SP5WWP with the tools built")
    ap.add_argument("--mode", choices=("stream", "packet"), required=True)
    ap.add_argument("--rate", type=float, required=True)
    ap.add_argument("--offset", type=float, default=0.0)
    ap.add_argument("file")
    a = ap.parse_args()
    iq = np.fromfile(a.file, np.complex64)
    sym = demod(iq, a.rate, a.offset)
    if a.mode == "stream":
        tool = os.path.join(a.sp5wwp, "m17-decoder", "m17-decoder-sym")
        p = subprocess.run([tool], input=sym.tobytes(), capture_output=True, timeout=120)
        for m in re.finditer(r"FN: ([0-9A-F]{4}) PLD: ([0-9A-F]{32})", p.stdout.decode(errors="replace")):
            print("FRAME %d %s" % (int(m.group(1), 16), m.group(2)))
    else:
        tool = os.path.join(a.sp5wwp, "m17-packet", "m17-packet-decode")
        p = subprocess.run([tool, "-f"], input=sym.tobytes(), capture_output=True, timeout=120)
        out = re.sub(r"\x1b\[[0-9;]*m", "", (p.stdout + p.stderr).decode(errors="replace"))
        # SMS: "Text: ..." (the decoder prints the text; rebuild type + text + NUL + CRC for the harness)
        for blk in out.split("Content")[1:]:
            mt = re.search(r"Text: (.*)\n", blk)
            mp = re.search(r"Payload: ((?:\s*[0-9A-F]{2})+)", blk)
            if mt and "Payload CRC: match" in blk:
                body = b"\x05" + mt.group(1).encode("latin-1") + b"\x00"
                print("PACKET %s" % (body + crc16_m17(body).to_bytes(2, "big")).hex().upper())
            elif mp:
                print("PACKET %s" % "".join(mp.group(1).split()))
    return 0


def crc16_m17(data):
    """M17 CRC-16 (poly 0x5935, init 0xFFFF), written from the specification."""
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x5935) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


if __name__ == "__main__":
    sys.exit(main())
