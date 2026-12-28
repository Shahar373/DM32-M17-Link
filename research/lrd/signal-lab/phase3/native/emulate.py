# SPDX-License-Identifier: MIT
"""Runs the code that the radio's own compiler made, instruction by instruction, on this computer. The disassembly is translated to C once: every
instruction becomes a statement and a count. So it answers three questions without a radio: does the compiled code give the same bits as the host's build,
how many instructions does each block of samples take, and how deep does the stack really go.

It does NOT know the processor's timing: cycles are ESTIMATED from the counts (cycles()). Nothing here is a measurement on hardware."""
import ctypes as C
import functools
import hashlib
import os
import re
import subprocess

import numpy as np

import build as B

CSKY = os.environ.get("CSKY_BIN", "")
FLAGS = ["-mcpu=ck803s", "-mlittle-endian", "-mno-high-registers", "-msoft-float", "-std=gnu11", "-Wall", "-Wextra", "-ffunction-sections", "-fdata-sections", "-fno-common"]       # the firmware's own (Makefile, platform.mk)
CLASSES = ("plain", "load", "store", "multiply", "divide", "branch", "taken", "call")


def tool(n):
    return f"{CSKY}/csky-elf-{n}"


def objects(variant="k9", order=1, opt="-Os", files=B.SRC):
    """Compile as the firmware would -> list of object files (and .su, .ci beside them)"""
    B.tables()
    src = b"".join((B.HERE / f).read_bytes() for f in (*B.SRC, "target.c", "lrd50.h", "lrd_tables.h", "lrd_text_tables.h")) + repr((B.defs(variant, order), opt, FLAGS)).encode()
    d = B.WORK / f"csky-{hashlib.sha256(src).hexdigest()[:12]}"
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for f in files:
        o = d / (f[:-2] + ".o")
        if not o.exists():
            subprocess.run([tool("gcc"), *FLAGS, opt, "-fstack-usage", *B.defs(variant, order), "-c", "-o", str(o), str(B.HERE / f)], check=True)
        out.append(o)
    return out


def _translate(dis):
    """objdump text -> C statements"""
    code, func, funcs = [], "", []
    R = lambda s: f"r[{s[1:]}]"                                                                          # noqa: E731
    for line in dis.split("\n"):
        if m := re.match(r"^([0-9a-f]+) <(.+)>:$", line):
            func = m[2]
            funcs.append(func)
            continue
        m = re.match(r"^\s+([0-9a-f]+):\t[0-9a-f ]+\t(\S+)\s*(.*?)(\s*//.*)?$", line)
        if not m or m[2].startswith("."):
            continue
        a, op, arg = int(m[1], 16), m[2], m[3].strip()
        p = [x.strip() for x in arg.split(",")] if arg else []
        size = 4 if len(line.split("\t")[1].replace(" ", "")) == 8 else 2
        k, s = "plain", None
        two = lambda f: (lambda z, x, y: f"{R(z)} = {f(x, y)};")(*(p if len(p) == 3 else [p[0], *p]))       # noqa: E731
        v = lambda s: R(s) if s[0] == "r" and s[1:].isdigit() else str(int(s, 0)) + "u"                        # noqa: E731
        i = lambda s: f"(int32_t){v(s)}"                                                                   # noqa: E731
        if op == "mov": s = f"{R(p[0])} = {R(p[1])};"
        elif op in ("movi", "lrw"): s, k = f"{R(p[0])} = {int(p[1], 0)}u;", "load" if op == "lrw" else k
        elif op == "movih": s = f"{R(p[0])} = {int(p[1], 0)}u << 16;"
        elif op in ("addi", "addu"): s = two(lambda x, y: f"{v(x)} + {v(y)}")
        elif op in ("subi", "subu"): s = two(lambda x, y: f"{v(x)} - {v(y)}")
        elif op in ("and", "andi"): s = two(lambda x, y: f"{v(x)} & {v(y)}")
        elif op in ("andn", "andni"): s = two(lambda x, y: f"{v(x)} & ~{v(y)}")
        elif op in ("or", "ori"): s = two(lambda x, y: f"{v(x)} | {v(y)}")
        elif op in ("bseti", "bclri"): s = f"{R(p[0])} = {v(p[-2])} {'|' if op == 'bseti' else '& ~'}{1 << int(p[-1])}u;"
        elif op in ("xor", "xori"): s = two(lambda x, y: f"{v(x)} ^ {v(y)}")
        elif op == "nor": s = two(lambda x, y: f"~({v(x)} | {v(y)})")
        elif op in ("lsl", "lsli"): s = two(lambda x, y: f"shl({v(x)}, {v(y)})")
        elif op in ("lsr", "lsri"): s = two(lambda x, y: f"shr({v(x)}, {v(y)})")
        elif op in ("asr", "asri"): s = two(lambda x, y: f"sar({v(x)}, {v(y)})")
        elif op == "rotli": s = two(lambda x, y: f"rol({v(x)}, {v(y)})")
        elif op == "mult": s, k = two(lambda x, y: f"{v(x)} * {v(y)}"), "multiply"
        elif op == "mulsh": s, k = two(lambda x, y: f"(uint32_t)((int32_t)(int16_t){v(x)} * (int16_t){v(y)})"), "multiply"
        elif op == "divu": s, k = two(lambda x, y: f"{v(x)} / {v(y)}"), "divide"
        elif op == "divs": s, k = two(lambda x, y: f"(uint32_t)({i(x)} / {i(y)})"), "divide"
        elif op == "addc": s = (lambda z, x, y: f"{{ uint64_t t = (uint64_t){R(x)} + {R(y)} + c; {R(z)} = (uint32_t)t; c = (uint32_t)(t >> 32); }}")(*(p if len(p) == 3 else [p[0], *p]))
        elif op == "subc": s = (lambda z, x, y: f"{{ uint64_t t = (uint64_t){R(x)} - {R(y)} - !c; {R(z)} = (uint32_t)t; c = !(t >> 32); }}")(*(p if len(p) == 3 else [p[0], *p]))
        elif op == "abs": s = f"{R(p[0])} = {i(p[1])} < 0 ? 0u - {R(p[1])} : {R(p[1])};"
        elif op == "ff1": s = f"{R(p[0])} = {R(p[1])} ? (uint32_t)__builtin_clz({R(p[1])}) : 32;"
        elif op == "bmaski": s = f"{R(p[0])} = {(1 << int(p[1])) - 1}u;"
        elif op == "zextb": s = f"{R(p[0])} = (uint8_t){R(p[1])};"
        elif op == "zexth": s = f"{R(p[0])} = (uint16_t){R(p[1])};"
        elif op == "sextb": s = f"{R(p[0])} = (uint32_t)(int8_t){R(p[1])};"
        elif op == "sexth": s = f"{R(p[0])} = (uint32_t)(int16_t){R(p[1])};"
        elif op in ("zext", "sext"):
            hi, lo = int(p[2]), int(p[3])
            s = f"{R(p[0])} = {'(uint32_t)((int32_t)' if op == 'sext' else '(uint32_t)('}({R(p[1])} << {31 - hi}) >> {31 - hi + lo});"
        elif op == "ins":
            hi, lo = int(p[2]), int(p[3])
            mask = ((1 << (hi - lo + 1)) - 1) << lo
            s = f"{R(p[0])} = ({R(p[0])} & {~mask & 0xffffffff}u) | ({R(p[1])} << {lo} & {mask}u);"
        elif op in ("incf", "inct"): s = f"if ({'!' if op == 'incf' else ''}c) {R(p[0])} = {R(p[1])} + {int(p[2], 0)}u;"
        elif op in ("decf", "dect"): s = f"if ({'!' if op == 'decf' else ''}c) {R(p[0])} = {R(p[1])} - {int(p[2], 0)}u;"
        elif op in ("movt", "movf"): s = f"if ({'!' if op == 'movf' else ''}c) {R(p[0])} = {R(p[1])};"
        elif op == "mvc": s = f"{R(p[0])} = c;"
        elif op == "mvcv": s = f"{R(p[0])} = !c;"
        elif op in ("cmpne", "cmpnei"): s = f"c = {v(p[0])} != {v(p[1])};"
        elif op in ("cmphs", "cmphsi"): s = f"c = {v(p[0])} >= {v(p[1])};"
        elif op in ("cmplt", "cmplti"): s = f"c = {i(p[0])} < {i(p[1])};"
        elif op in ("tst",): s = f"c = ({R(p[0])} & {R(p[1])}) != 0;"
        elif op == "btsti": s = f"c = {R(p[0])} >> {int(p[1])} & 1;"
        elif op[:2] in ("ld", "st") and "." in op:
            m2 = re.match(r"(r\d+),\s*\((r\d+),\s*(.+)\)", arg)
            kind = op.split(".")[1]
            x = re.match(r"(r\d+) << (\d)", m2[3])
            ad = f"{R(m2[2])} + " + (f"({R(x[1])} << {x[2]})" if x else f"{int(m2[3], 0)}u")
            t = {"b": "uint8_t", "h": "uint16_t", "w": "uint32_t", "bs": "int8_t", "hs": "int16_t"}[kind]
            if op[0] == "l": s, k = f"{R(m2[1])} = (uint32_t)*({t} *)(M + chk({ad}, {1 if t.endswith('8_t') else 2 if '16' in t else 4}));", "load"
            else: s, k = f"*({t} *)(M + chk({ad}, {1 if t.endswith('8_t') else 2 if '16' in t else 4})) = ({t}){R(m2[1])};", "store"
        elif op in ("push", "pop"):
            regs = []
            for q in p:
                b = [int(y[1:]) for y in q.split("-")]
                regs += range(b[0], b[-1] + 1)
            n = len(regs)
            if op == "push":
                s = f"r[14] -= {4 * n}; " + " ".join(f"*(uint32_t *)(M + r[14] + {4 * j}) = r[{q}];" for j, q in enumerate(regs)) + f" n[{CLASSES.index('store')}] += {n}; if (r[14] < low) low = r[14];"
            else:
                s = " ".join(f"r[{q}] = *(uint32_t *)(M + r[14] + {4 * j});" for j, q in enumerate(regs)) + f" r[14] += {4 * n}; n[{CLASSES.index('load')}] += {n}; pc = r[15]; goto ret;"
            k = "call"
        elif op in ("rts", "jmp"): s, k = f"pc = {R(p[0]) if p else 'r[15]'}; goto ret;", "call"
        elif op == "bsr": s, k = f"r[15] = {a + size}u; goto L{int(p[0], 0):x};", "call"
        elif op == "br": s, k = f"goto L{int(p[0], 0):x};", "taken"
        elif op in ("bt", "bf", "bez", "bnez", "bhsz", "blz", "blsz", "bhz"):
            q = {"bt": "c", "bf": "!c"}.get(op) or f"{i(p[0])} {dict(bez='==', bnez='!=', bhsz='>=', blz='<', blsz='<=', bhz='>')[op]} 0"
            s, k = f"if ({q}) {{ n[{CLASSES.index('taken')}]++; goto L{int(p[-1], 0):x}; }}", "branch"
        elif op in ("bkpt", "sync", "trap"): s = "bad = 1; return;"
        if s is None:
            raise ValueError(line)
        if op in ("subi", "subu") and p[0] == "r14":
            s += " if (r[14] < low) low = r[14];"
        code.append((a, func, CLASSES.index(k), s))
    return code, funcs


@functools.cache
def machine(variant="k9", order=1, opt="-Os", extra=None):
    """extra: (folder, C files in it) to be linked in as well"""
    o = objects(variant, order, opt, (*B.SRC, "target.c"))
    d = o[0].parent
    if extra:
        d = extra[0]
        for f in extra[1]:
            subprocess.run([tool("gcc"), *FLAGS, "-w", opt, f"-I{d}", "-c", "-o", str(d / f"{f[:-2]}.o"), str(d / f)], check=True)
            o.append(d / f"{f[:-2]}.o")
    elf = d / "all.elf"
    so = d / f"machine-{hashlib.sha256(open(__file__, 'rb').read()).hexdigest()[:8]}.so"
    if not elf.exists():
        subprocess.run([tool("gcc"), *FLAGS[:4], "-nostartfiles", "--specs=nosys.specs", "-Wl,-Ttext=0x1000", *(["-Wl,-Tbss=0x200000"] if extra else []), "-Wl,-e,lrd_block", "-o", str(elf), *map(str, o), "-lgcc", "-lc", "-lgcc"], check=True)        # the receiver itself has no static memory, other code may
    dis = subprocess.run([tool("objdump"), "-d", str(elf)], check=True, capture_output=True, text=True).stdout
    code, funcs = _translate(dis)
    if not so.exists():
        has = {a for a, *_ in code}
        body = "\n".join(f"L{a:x}: n[{k}]++; f[{funcs.index(fn)}]++; {s}" for a, fn, k, s in code)
        body = re.sub(r"goto L([0-9a-f]+);", lambda m: m[0] if int(m[1], 16) in has else "bad = 2; return;", body)
        ret = "\n".join(f"case {a}: goto L{a:x};" for a, *_ in code)
        c = f"""#include <stdint.h>
#include <string.h>
uint8_t M[1 << 22]; uint32_t r[16]; uint64_t n[{len(CLASSES)}], f[{len(funcs)}]; uint32_t low, bad;
static inline uint32_t shl(uint32_t a, uint32_t b) {{ b &= 63; return b > 31 ? 0 : a << b; }}
static inline uint32_t shr(uint32_t a, uint32_t b) {{ b &= 63; return b > 31 ? 0 : a >> b; }}
static inline uint32_t sar(uint32_t a, uint32_t b) {{ b &= 63; return (uint32_t)((int32_t)a >> (b > 31 ? 31 : b)); }}
static inline uint32_t rol(uint32_t a, uint32_t b) {{ return b ? a << b | a >> (32 - b) : a; }}
static inline uint32_t chk(uint32_t a, uint32_t s) {{ if (a & (s - 1) || a >= sizeof M || a < 0x1000) {{ bad = a | 1u << 31; return 0; }} return a; }}
void go(uint32_t pc) {{ uint32_t c = 0;
ret: if (bad || pc == 0xfffff0) return;
switch (pc) {{ {ret}
default: bad = 3; return; }}
{body}
}}
"""
        p = d / f"machine-{os.getpid()}.c"
        p.write_text(c)
        t = so.with_suffix(f".{os.getpid()}")
        subprocess.run(["cc", "-O1", "-w", "-fno-strict-aliasing", "-fwrapv", "-shared", "-fPIC", "-o", str(t), str(p)], check=True)
        t.replace(so)
    nm = subprocess.run([tool("nm"), str(elf)], check=True, capture_output=True, text=True).stdout
    sym = {q[2]: int(q[0], 16) for q in (x.split() for x in nm.split("\n")) if len(q) == 3}
    image = d / "all.bin"
    subprocess.run([tool("objcopy"), "-O", "binary", str(elf), str(image)], check=True)
    head = subprocess.run([tool("objdump"), "-h", str(elf)], check=True, capture_output=True, text=True).stdout
    base = min(int(q.split()[3], 16) for q in head.split("\n") if re.match(r"\s*\d+ \.", q) and int(q.split()[3], 16))
    return str(so), sym, funcs, image.read_bytes(), base


class Radio:
    """One processor with the receiver in it."""
    STACK, HEAP = 0x3f0000, 0x100000

    def __init__(self, formats, variant="k9", order=1, opt="-Os", hp_hz=0., extra=None):
        so, self.sym, self.funcs, image, base = machine(variant, order, opt, extra)
        import shutil
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".so", delete=False) as t:                      # a copy of its own: every machine has its own memory
            shutil.copy(so, t.name)
        self.l = C.CDLL(t.name)
        os.unlink(t.name)
        self.mem = (C.c_uint8 * (1 << 22)).in_dll(self.l, "M")
        self.m = np.frombuffer(self.mem, np.uint8)
        self.r = (C.c_uint32 * 16).in_dll(self.l, "r")
        self.n = np.frombuffer((C.c_uint64 * len(CLASSES)).in_dll(self.l, "n"), np.uint64)
        self.f = np.frombuffer((C.c_uint64 * len(self.funcs)).in_dll(self.l, "f"), np.uint64)
        self.low, self.bad = C.c_uint32.in_dll(self.l, "low"), C.c_uint32.in_dll(self.l, "bad")
        self.m[base:base + len(image)] = np.frombuffer(image, np.uint8)
        self.par, self.x = self.HEAP, self.HEAP + 0x100
        self.d = self.HEAP + 0x10000
        q = bytes(B.par(formats, hp_hz=hp_hz))
        self.m[self.par:self.par + len(q)] = np.frombuffer(q, np.uint8)
        self.formats, self.clock, self.blocks, self.deepest = formats, 0, [], 0
        self.call("lrd_open", self.d, self.par)

    def call(self, name, *a):
        self.n[:] = 0
        more = np.array([v & 0xffffffff for v in a[4:]], np.uint32).tobytes()            # four in registers, the others on the stack
        for i, v in enumerate(a[:4]):
            self.r[i] = v & 0xffffffff
        self.m[self.STACK:self.STACK + len(more)] = np.frombuffer(more, np.uint8)
        self.r[14] = self.low.value = self.STACK
        self.r[15] = 0xfffff0
        self.l.go(C.c_uint32(self.sym[name]))
        if self.bad.value:
            raise RuntimeError(f"{name}: {self.bad.value:#x}")
        self.used = dict(zip(CLASSES, map(int, self.n)))
        self.stack = self.STACK - self.low.value
        return C.c_int32(self.r[0]).value

    def sym_text(self, b, at):
        self.m[at:at + len(b)] = np.frombuffer(b, np.uint8)
        return at

    def feed(self, x):
        """Blocks of 256 samples -> events as (what, format, clock, bits, tag); .blocks: per block (state before, counts, stack)"""
        out = []
        for i in range(0, len(x) - 255, 256):
            self.m[self.x:self.x + 512] = np.frombuffer(np.asarray(x[i:i + 256], np.int16).tobytes(), np.uint8)
            s = self.call("t_state", self.d)
            ev = self.call("lrd_block", self.d, self.x, 256)
            self.blocks.append((s, self.used, self.stack))
            self.clock += 256
            if ev:
                b, t, f = self.call("t_bits", self.d), self.call("t_tag", self.d), self.call("t_fmt", self.d)
                out.append((ev, f, self.clock, bytes(self.m[b:b + 56]), bytes(self.m[t:t + 64])))
        return out


def cycles(u, low=True):
    """ESTIMATE from the counts. low: everything takes one cycle, a taken branch and a call two, a division 10. high: a load two, a taken branch three, a call four, a
    division 35, and a quarter more for the flash behind the cache. S1's rule (1.2 to 2 cycles an instruction) lies in between"""
    if low:
        return sum(u.values()) - u["taken"] + 2 * u["taken"] + u["call"] + 9 * u["divide"]
    i = u["plain"] + u["store"] + 2 * u["load"] + 2 * u["multiply"] + 35 * u["divide"] + u["branch"] + 3 * u["taken"] + 4 * u["call"]
    return 1.25 * i


def instructions(u):
    return u["plain"] + u["load"] + u["store"] + u["multiply"] + u["divide"] + u["branch"] + u["call"]
