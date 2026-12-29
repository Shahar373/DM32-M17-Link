# SPDX-License-Identifier: MIT
"""The one measured time there is, used as an anchor for the cycle estimate. RadioFoundry timed its soft modem on a radio of this platform, P25 profile, on noise: 8.5 % of the processor
(docs/spec/air-interface.md 6.1; MEASURED UPSTREAM, on another build and not on this work's code). Here the same function is COUNTED on noise in the radio's machine code. -> anchor.csv"""
import subprocess
import time

from sig4 import J, R, np, save, show
from emulate import cycles, instructions
import emulate as M

BUDGET, MEASURED = 5.376e6, 8.5


def main(t0):
    p = J.B.WORK / "anchor4"
    p.mkdir(parents=True, exist_ok=True)
    inc = [f"-I{J.TREE / q}" for q in ("core", "hal", "boards/dm32")]
    o = []
    for f in [J.TREE / f"core/{f}.c" for f in ("air/air_softmodem", "air/air_framer", "p25/p25_rx", "p25/p25_unit", "fec/bch63", "fec/gf64", "fec/golay", "fec/hamming", "fec/trellis", "fec/rs63")] + [J.P4 / "native/anchor.c"]:
        if f.exists():
            o.append(p / (f.stem + ".o"))
            subprocess.run([M.tool("gcc"), *M.FLAGS[:5], "-w", "-Os", "-ffunction-sections", "-fdata-sections", "-fno-common", *J.firmware_flags(), *inc, "-c", "-o", str(o[-1]), str(f)], check=True)
    subprocess.run([M.tool("gcc"), *M.FLAGS[:4], "-nostartfiles", "--specs=nosys.specs", "-Wl,--gc-sections", "-Wl,-Ttext=0x1000", "-Wl,-Tbss=0x200000", "-Wl,-e,door_open", *(f"-Wl,-u,{s}" for s in ("door_modem", "lrd_open", "lrd_block")), "-o", str(p / "all.elf"), *map(str, o), "-lgcc", "-lc", "-lgcc"], check=True)
    T = M.Radio([(440, 96)], "k9-tight", 1, "-Os", extra=(p, ()))
    T.call("door_open")
    r = np.random.default_rng(5)
    x = R.dm32(R.Channel(0.).apply(np.zeros(120 * R.FS, complex), r, 0., 0.))
    u = []
    for i in range(0, len(x) - 255, 256):
        T.m[T.x:T.x + 512] = np.frombuffer(x[i:i + 256].tobytes(), np.uint8)
        T.call("door_modem", T.x)
        u.append((instructions(T.used), cycles(T.used), cycles(T.used, False)))
    n, lo, hi = np.array(u).mean(0)
    row = dict(what="soft modem and framer, P25 profile, noise", blocks=len(u), instructions_a_block=n, low_pct=lo / BUDGET * 100, high_pct=hi / BUDGET * 100, measured_upstream_pct=MEASURED, cycles_an_instruction=MEASURED / 100 * BUDGET / n, place_between_low_0_and_high_1=(MEASURED / 100 * BUDGET - lo) / (hi - lo))
    save("anchor", [row], t0)
    show([row])


if __name__ == "__main__":
    main(time.time())
