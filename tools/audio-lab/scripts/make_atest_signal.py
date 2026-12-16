# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 22C: the Audio Test's built-in synthetic test signal (firmware/apps/m17l_atest.c, sig_a / sig_i).

Two one-period (64 samples = 125 Hz at 8 kHz) vowel-like harmonic complexes, /a/ and /i/, about -20 dBFS RMS before
the syllable envelope, with peaks at -6 dBFS at most: a reference that never sets off the meter's saturation warning
(-1 dBFS) or the clip count. Phase 22C review: the first tables (-14 dBFS RMS, peaks to -0.8 dBFS) did. Deterministic: no randomness, no recording. Prints the C tables; --check compares them with the
tables in m17l_atest.c (exit 1 on a difference).
"""
import math
import re
import sys
from pathlib import Path

N = 64


def period(formants):
    x = [0.0] * N
    for h in range(1, 32):
        f = h * 8000 / N
        r = sum(a / math.sqrt(1 + ((f - fc) / (bw / 2)) ** 2) for fc, bw, a in formants)
        g = r / h ** 0.3
        ph = -math.pi / 2 * h * 0.37
        for n in range(N):
            x[n] += g * math.cos(2 * math.pi * h * n / N + ph)
    m = max(abs(v) for v in x)
    rms = math.sqrt(sum(v * v for v in x) / N)
    s = 32767 * 10 ** (-20 / 20) / rms
    if m * s > 16384:
        s = 16384 / m
    return [int(round(v * s)) for v in x]


TABLES = {"sig_a": period([(730, 90, 1.0), (1090, 110, 0.6), (2440, 170, 0.25)]),
          "sig_i": period([(270, 60, 1.0), (2290, 100, 0.35), (3010, 120, 0.2)])}


def c_tables() -> str:
    out = []
    for name, t in TABLES.items():
        rows = ["\t" + ", ".join(str(v) for v in t[k:k + 16]) + "," for k in range(0, N, 16)]
        out.append(f"static const int16_t {name}[{N}] = {{\n" + "\n".join(rows) + "\n};")
    return "\n".join(out) + "\n"


def main() -> int:
    if "--check" in sys.argv:
        src = (Path(__file__).resolve().parents[3] / "firmware/apps/m17l_atest.c").read_text(encoding="utf-8")
        for name, t in TABLES.items():
            m = re.search(r"static const int16_t " + name + r"\[64\] = \{([^}]*)\}", src)
            got = [int(v) for v in re.findall(r"-?\d+", m.group(1))] if m else None
            if got != t:
                print(f"{name}: differs from the generator", file=sys.stderr)
                return 1
        print("test signal tables match")
        return 0
    sys.stdout.write(c_tables())
    return 0


if __name__ == "__main__":
    sys.exit(main())
