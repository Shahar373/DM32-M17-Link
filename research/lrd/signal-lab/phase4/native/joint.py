# SPDX-License-Identifier: MIT
"""FP3.1 candidate 4's own receive chain and LRD on the same samples, in two builds of the same files: for this computer (Host: fast, for what is heard), and by the radio's compiler for phase 3's
emulate.py (Target: instructions COUNTED block by block; no timing of a radio is known here).
M17LINK_FW_TREE=<prepared tree of candidate 4>, CSKY_BIN=<folder of csky-elf-gcc>"""
import ctypes as C
import functools
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

P4 = Path(__file__).resolve().parents[1]
P3 = P4.parent / "phase3"
sys.path[:0] = [p for p in (str(P3 / "native"), str(P4 / "integration")) if p not in sys.path]
import build as B  # noqa: E402
import emulate as M  # noqa: E402

TREE = Path(os.environ.get("M17LINK_FW_TREE", "."))
FW = [f"core/{f}.c" for f in ("air/air_softmodem", "air/air_framer", "m17/m17_rx", "m17/m17_air", "m17/m17_frame", "m17/m17_packet", "m17/m17_bert", "m17hd/m17hd_air", "m17hd/m17hd_rx", "m17hd/m17hd_code", "m17hd/m17hd_data", "fec/conv", "fec/golay")]
LRD = ("lrd_rx.c", "lrd_code.c", "lrd_link.c", "lrd_msg.c")
STRATEGY = {"A": {}, "B": dict(STAGE=40, HOLD=75), "C": dict(LRD_REST=1), "B+C": dict(STAGE=40, HOLD=75, LRD_REST=1), "timed": dict(LRD_TIMES=1)}
CLASSES = M.CLASSES


def edit(s, a, b):
    assert s.count(a) == 1, a
    return s.replace(a, b)


def staged(name, s):
    """Strategy B as an edit of phase 3's files, which stay as they are. The full search looks at the last 20 ms every 6.7 ms. The first stage does so every third time, 26.7 ms after the last one, so
    that all three positions within a tone get their turn. The full search takes over for HOLD hops when any sum reaches STAGE quarter nats; it ends when none has for so long"""
    if name == "lrd50.h":
        return edit(s, "	uint8_t words, who;\n} lrd_finder_t;", "	uint8_t words, who;\n	uint32_t wake;                  // hop at which a sum was last above STAGE\n} lrd_finder_t;")
    if name == "lrd_rx.c":
        s = edit(s, "		uint8_t *row[8];\n", "		uint8_t *row[8];\n		int up = 0;\n")
        s = edit(s, "				add(row[j] + b, e[LRD_WORD[j]]);\n		}\n", "				{ add(row[j] + b, e[LRD_WORD[j]]); up |= row[j][b] >= STAGE; }\n		}\n		if (up)\n			f->wake = hop;\n")
        return edit(s, "	const uint16_t *pw = whole && now ? spectrum(d, x) : 0;\n", "	const bool look = d->state != LRD_SEARCH || d->u.f.best || d->hop - d->u.f.wake < HOLD || d->hop % 3 == d->hop / 3 % 3;\n	const uint16_t *pw = whole && now && look ? spectrum(d, x) : 0;\n#ifdef LOOKS\n	extern uint32_t t_looks, t_hops;\n	t_hops += d->state == LRD_SEARCH;\n	t_looks += pw && d->state == LRD_SEARCH;\n#endif\n")
    return s


def firmware_flags():
    """What the firmware's own command line for its modem says, without the paths: the build folder of m17link-dedicated keeps it"""
    import shlex
    w = shlex.split((TREE / "build/m17link-m17link-dedicated/flags").read_text())
    return list(dict.fromkeys(x for x in w if x.startswith("-D")))


def sources(strategy):
    B.tables()
    t = {n: (B.HERE / n).read_text() for n in (*LRD, "lrd50.h", "lrd_tables.h", "lrd_text_tables.h", "target.c")}
    if "STAGE" in STRATEGY[strategy]:
        t = {n: staged(n, s) for n, s in t.items()}
    t["lrd_port.c"] = edit((P4 / "integration/lrd_port.c").read_text(), '"../m17hd/m17hd_air.h"', '"m17hd/m17hd_air.h"')
    t["lrd_port.c"] += "\nuint32_t t_state_now(void) { return s.rx.par ? s.rx.state : 0; }\n#ifdef LOOKS\nuint32_t t_looks, t_hops;\nuint32_t t_look(int i) { return i ? t_hops : t_looks; }\n#endif\n"            # for the statistics
    t["lrd_port.h"] = (P4 / "integration/lrd_port.h").read_text()
    t["door.c"] = (P4 / "native/door.c").read_text()
    return t


def folder(strategy, target):
    d = [*B.defs("k9-tight", 1), f"-DLRD_TURN={B.par([(0, 0)]).turn}u", *(f"-D{k}={v}" for k, v in STRATEGY[strategy].items())]
    if "LRD_REST" not in STRATEGY[strategy]:
        d.append("-DLRD_REST=0")
    fw = [x for x in firmware_flags() if x[:8] != "-DLRD_"] + ["-DM17HD_HOST_PIPE=1"]
    t = sources(strategy)
    h = hashlib.sha256(repr((t, d, fw, [(f, (TREE / f).read_bytes()) for f in FW], Path(__file__).read_bytes(), target)).encode()).hexdigest()[:12]
    p = B.WORK / f"joint-{'csky' if target else 'host'}-{h}"
    p.mkdir(parents=True, exist_ok=True)
    for n, s in t.items():
        if not (p / n).exists():
            (p / n).write_text(s)
    inc = [f"-I{p}", *(f"-I{TREE / q}" for q in ("core", "core/m17", "core/m17hd", "hal", "m17link_apps", "boards/dm32", "platform/hrc7000"))]
    return p, d, fw, inc


@functools.cache
def host(strategy):
    p, d, fw, inc = folder(strategy, False)
    so = p / "joint.so"
    if not so.exists():
        t = p / f"joint.{os.getpid()}"
        subprocess.run(["cc", "-O2", "-w", "-DLOOKS", "-std=gnu11", "-shared", "-fPIC", "-Wl,-z,defs", *fw, *d, *inc, "-o", str(t), *(str(TREE / f) for f in FW), *(str(p / f) for f in (*LRD, "lrd_port.c", "door.c")), "-lm"], check=True)
        t.replace(so)
    return so


@functools.cache
def target(strategy):
    """-> folder with all.elf in it: phase 3's emulate.machine() takes it from there"""
    p, d, fw, inc = folder(strategy, True)
    if not (p / "all.elf").exists():
        cc = [M.tool("gcc"), *M.FLAGS[:5], "-w", "-Os", "-ffunction-sections", "-fdata-sections", "-fno-common", *fw, *d, *inc]
        o = []
        for f in [TREE / f for f in FW] + [p / f for f in (*LRD, "lrd_port.c", "door.c", "target.c")]:
            o.append(p / (f.stem + ".o"))
            subprocess.run([*cc, "-c", "-o", str(o[-1]), str(f)], check=True)
        subprocess.run([M.tool("gcc"), *M.FLAGS[:4], "-nostartfiles", "--specs=nosys.specs", "-Wl,-Ttext=0x1000", "-Wl,-Tbss=0x200000", "-Wl,-e,door_open", "-o", str(p / "t.elf"), *map(str, o), "-lgcc", "-lc", "-lgcc"], check=True)
        (p / "t.elf").replace(p / "all.elf")
    return p


def _translate(dis, was=M._translate):
    """Phase 3's translator knows the instructions that LRD uses. FP3.1's modem has two more: a call through a pointer, and the turning round of a word's bytes"""
    more, out = {}, []
    for x in dis.split("\n"):
        if m := re.match(r"^\s+([0-9a-f]+):\t[0-9a-f ]+\t(jsr|revb)\s+(.*?)\s*(//.*)?$", x):
            a, r = int(m[1], 16), [int(q[1:]) for q in m[3].split(", ")]
            more[a] = ("call", f"{{ uint32_t t = r[{r[0]}]; r[15] = {a + 2}u; pc = t; goto ret; }}") if m[2] == "jsr" else ("plain", f"r[{r[0]}] = __builtin_bswap32(r[{r[1]}]);")
            x = x[:x.index(m[2])] + "bkpt"
        out.append(x)
    code, funcs = was("\n".join(out))
    return [(a, f, CLASSES.index(more[a][0]), more[a][1]) if a in more else (a, f, k, s) for a, f, k, s in code], funcs


M._translate = _translate
OWN = 0x4B0B9                                           # the address of HD DATA's receiver
PAIR = 7654321


class Msg(C.Structure):
    _fields_ = [("pair", C.c_uint32), ("nbits", C.c_uint16), ("msg", C.c_uint8), ("sure", C.c_bool), ("bits", C.c_uint8 * 53)]


STATS = ("blocks", "rested", "gaps", "blind", "opened", "done", "dropped", "missed")


class Host:
    """One radio of its own on this computer"""
    def __init__(self, strategy="A", lrd=True, own=OWN):
        with tempfile.NamedTemporaryFile(suffix=".so", delete=False) as t:
            shutil.copy(host(strategy), t.name)
        self.l = C.CDLL(t.name)
        os.unlink(t.name)
        self.l.door_get.restype = self.l.door_stat.restype = C.c_uint32
        self.l.door_open(C.c_uint32(own), int(lrd), C.c_uint32(PAIR))
        self.t, self.heard, self.opens = 0, [], []

    def get(self, i):
        return self.l.door_get(i)

    def stats(self):
        return dict(zip(STATS, (self.l.door_stat(i) for i in range(8))))

    def block(self, x, gap=False):
        x = np.ascontiguousarray(x, np.int16)
        p = x.ctypes.data_as(C.c_void_p)
        self.l.door_modem(p, int(gap))
        self.l.door_lrd(p, int(gap))
        self.t += 1
        self.l.door_tick(1)
        while self.get(7):
            pass
        m = Msg()
        if self.l.door_take(C.byref(m)):
            self.heard.append((self.t, m.msg, m.sure, bytes(m.bits)[:(m.nbits + 7) // 8]))

    def feed(self, x):
        for i in range(0, len(x) - 255, 256):
            self.block(x[i:i + 256])
        return self


class Target(M.Radio):
    """The radio's own machine code. block() -> counts of the ordinary modem's part, of LRD's part"""
    def __init__(self, strategy="A", lrd=True, own=OWN):
        super().__init__([(440, 96)], "k9-tight", 1, "-Os", extra=(target(strategy), ()))
        self.call("door_open", own, int(lrd), PAIR)
        self.t = 0

    def block(self, x, gap=False):
        self.m[self.x:self.x + 512] = np.frombuffer(np.asarray(x, np.int16).tobytes(), np.uint8)
        self.call("door_modem", self.x, int(gap))
        a = self.used, self.stack
        self.call("door_lrd", self.x, int(gap))
        b = self.used, self.stack
        self.call("door_tick", 1)
        while self.call("door_get", 7):
            pass
        self.t += 1
        return a, b

    def get(self, i):
        return self.call("door_get", i) & 0xffffffff

    def stats(self):
        return dict(zip(STATS, (self.call("door_stat", i) for i in range(8))))


if __name__ == "__main__":
    for q in sys.argv[1:] or STRATEGY:
        print(q, host(q), target(q) if M.CSKY else "")
