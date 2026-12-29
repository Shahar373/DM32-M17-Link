"""race.c against S2's service and receiver, plain and under address and undefined-behaviour sanitizers. usage: race.py [seconds]
A signal plays the modem's task and interrupts the radio's task at any instruction; time runs some 300 (plain) and 20 (sanitizers) times faster than real."""
import subprocess, sys, os
from review3 import *
import station as ST, build as B
r = rng(3); xs, w = [], []
for bits, f in ((96, 0), (176, 1), (448, 3), (96, 0), (96, 0), (176, 1)):
    i = info_of(r, bits); xs.append(burst(f, i, PAIR, number(i, int(r.integers(8))), r, cn0=30, tail=.8)); w.append(np.packbits(i).tobytes().ljust(53, b"\0"))
np.concatenate(xs).astype("<i2").tofile(WORK/"tape.bin"); (WORK/"want.bin").write_bytes(b"".join(w)); B.tables()
d = [*B.defs(V, 1), "-DLRD_HOST", f"-DLRD_TURN={B.par([(0, 0)]).turn}u", "-DLRD_FORMATS="+",".join(f"{{{n},{k}}}" for n, k in ST.FORMATS)]; sec = sys.argv[1] if len(sys.argv) > 1 else "40"; ps, rows = [], []
for name, fl, us in (("plain", ["-O2"], "100"), ("sanitizers", ["-O1", "-g", "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined"], "1500")):
    subprocess.run(["cc", *fl, "-std=gnu11", "-w", *d, f"-I{B.HERE}", f"-I{ST.SVC}", "-o", str(WORK/name), str(HERE/"race.c"), *(str(B.HERE/f) for f in B.SRC), str(ST.SVC/"lrd_svc.c")], check=True)
    ps.append((name, subprocess.Popen([str(WORK/name), sec, str(WORK/"tape.bin"), "6", "1", str(WORK/"want.bin"), us], stdout=subprocess.PIPE, text=True, env={**os.environ, "ASAN_OPTIONS": "detect_leaks=0"})))
for n, p in ps:
    o, _ = p.communicate(); rows.append(dict(build=n, exit=p.returncode, **json.loads(o))); print(rows[-1])
save("race", rows, "HOST")
