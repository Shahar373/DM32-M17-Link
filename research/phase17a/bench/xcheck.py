#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 17A research: cross-check every built adapter against pyca/cryptography (AES-256-CTR, 128-bit counter).

Synthetic inputs from a fixed-seed PRNG (random.Random(17)), so the run is reproducible. These are NOT keys and are
never used for anything but this comparison. One extra case puts the counter's low 32 bits at 0xFFFFFFFF so the
next block carries into bit 32: a 128-bit counter (NIST SP 800-38A's standard incrementing function over the whole
block) and a 96+32 counter (BearSSL's CTR API) give different keystreams there; the adapter for BearSSL refuses it.
"""
import random
import subprocess
import sys
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

N = int(sys.argv[2]) if len(sys.argv) > 2 else 200
work = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("_work") / "host"
rng = random.Random(17)
cases = []
for i in range(N):
    key = bytes(rng.getrandbits(8) for _ in range(32))
    ctr = bytearray(rng.getrandbits(8) for _ in range(16))
    ctr[12] &= 0x7F                     # keep clear of a 32-bit carry for the ordinary cases
    ln = rng.choice([0, 1, 15, 16, 17, 31, 33, 80, 98, 112, 823]) if i < 40 else rng.randrange(0, 824)
    pt = bytes(rng.getrandbits(8) for _ in range(ln))
    cases.append((key, bytes(ctr), pt))
carry = (bytes(range(32)), bytes(12) + b"\xff\xff\xff\xff", bytes(48))   # crosses the 32-bit boundary
cases.append(carry)


def ref(key, ctr, pt):
    e = Cipher(algorithms.AES256(key), modes.CTR(ctr)).encryptor()
    return (e.update(pt) + e.finalize()).hex()


expected = [ref(*c) for c in cases]
stdin = "".join(f"{k.hex()} {c.hex()} {p.hex()}\n" for k, c, p in cases)
ok_all = True
for exe in sorted(work.iterdir()):
    lines = subprocess.run([str(exe), "xcheck"], input=stdin, capture_output=True, text=True).stdout.split("\n")[: len(cases)]
    good = sum(1 for a, b in zip(lines[:-1], expected[:-1]) if a == b)
    last = lines[-1]
    carry_res = "match" if last == expected[-1] else ("REFUSED" if last == "REFUSED" else "DIFFERS")
    ok = good == len(cases) - 1 and carry_res in ("match", "REFUSED")
    ok_all &= ok
    print(f"{exe.name:18s} ordinary {good}/{len(cases) - 1} identical to pyca/cryptography; 32-bit carry case: {carry_res}"
          f"{'' if ok else '  <-- FAIL'}")
import cryptography
print(f"reference: pyca/cryptography {cryptography.__version__}; cases={len(cases)} (seed 17)")
sys.exit(0 if ok_all else 1)
