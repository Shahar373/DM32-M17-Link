#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Cost of the codecs and Viterbi decoders the FP2.1 study did not measure.
 CK803S link (csky-elf-gcc -O2): text, data, bss against an empty harness. ARM soft-float proxy under qemu-arm: instructions per operation,
 heap bytes requested by the codec's init, painted stack. The ARM figures are a PROXY, never a DM32 time.
Output: results/cost_extra.json. Needs bench/build_codecs.sh, firmware/scripts/fetch_toolchain.sh, gcc-arm-linux-gnueabi, qemu-user."""
import glob, json, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parents[1]
W, C = HERE / "_work" / "cost", HERE / "_work" / "codecs"
CSKY = str(HERE.parents[1] / "firmware/_work/toolchain/opt/csky-elf/bin/csky-elf-")
CF = ["-O2", "-std=gnu99", "-w", "-ffunction-sections", "-fdata-sections"]
CK, ARM = ["-mcpu=ck803s", "-mdsp"], ["-mthumb", "-march=armv7-a", "-mfloat-abi=soft"]
FR = 15


def amr():
    a = C / "opencore-amr-0.1.6"
    o = a / "opencore/codecs_v2/audio/gsm_amr"
    inc = [a / "oscl", *(o / "amr_nb" / d for d in ("enc/src", "enc/include", "common/include", "dec/include", "dec/src")), o / "common/dec/include"]
    names = {p.stem for p in (a / "amrnb").glob("*.lo")} - {"wrapper"}
    src = list({p.stem: p for p in o.glob("amr_nb/*/src/*.cpp") if p.stem in names}.values()) + [a / "amrnb/wrapper.cpp"]
    return src, ["-I" + str(i) for i in inc] + ["-x", "c"]


def speex():
    a = C / "speex-1.2.1"
    skip = ("test", "speexdec", "speexenc", "wav_io", "kiss_fftr", "exc_10_16_table_")
    return [p for p in (a / "libspeex").glob("*.c") if not p.stem.startswith("test")], ["-DHAVE_CONFIG_H", f"-I{a}", f"-I{a}/include", f"-I{a}/libspeex", "-DOS_SUPPORT_CUSTOM"][:4]


def opus():
    a = C / "opus-1.5.2"
    mk = {}
    for f in ("silk_sources.mk", "celt_sources.mk", "opus_sources.mk"):
        for m in re.finditer(r"^(\w+)\s*=\s*((?:.*\\\n)*.*)", (a / f).read_text(), re.M):
            mk[m[1]] = m[2].replace("\\\n", " ").split()
    src = [a / s for k in ("SILK_SOURCES", "SILK_SOURCES_FIXED", "CELT_SOURCES", "OPUS_SOURCES") for s in mk[k]]
    return src, [f"-I{a}/{d}" for d in ("include", "celt", "silk", "silk/fixed", "src", ".")] + ["-DOPUS_BUILD", "-DFIXED_POINT", "-DDISABLE_FLOAT_API", "-DVAR_ARRAYS", "-DOPUS_VERSION=\"x\""]


JOBS = [("AMR-NB 4.75", 1, amr), ("AMR-NB 5.90", 2, amr), ("Speex NB 5.95", 3, speex), ("Opus NB 6 kbit/s (SILK, complexity 0, 20 ms)", 4, opus)]
VIT = [("Viterbi K=5, 184 steps", 5, None), ("Viterbi K=7, 184 steps", 6, None)]


def sh(cmd, **k):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, **k)
    if r.returncode:
        raise RuntimeError(" ".join(map(str, cmd))[:300] + "\n" + "\n".join(l for l in r.stderr.decode().splitlines() if "warning" not in l and "in function" not in l and "garbage" not in l)[-900:])
    return r.stdout


def objs(tag, cc, arch, src, fl):
    d = W / tag
    d.mkdir(parents=True, exist_ok=True)

    def one(s):
        o = d / (Path(s).parent.name + "_" + Path(s).stem + ".o")
        if not o.exists():
            f = [x for x in fl if x != "-x" and x != "c"]
            sh([cc, *arch, *CF, *f, *(["-x", "c"] if "-x" in fl else []), *(["-Wno-implicit-function-declaration", "-Dadd=add_16"] if Path(s).stem == "vad1" else []), "-c", s, "-o", o])
        return o
    with ThreadPoolExecutor(3) as p:
        return list(p.map(one, src))


def size(elf):
    return [int(x) for x in sh([CSKY + "size", "-B", elf]).decode().splitlines()[-1].split()[:3]]


def insns(exe, args):
    """Instructions executed: qemu's one-line-per-instruction log, counted on the fly."""
    fifo = str(exe) + ".fifo"
    if os.path.exists(fifo):
        os.remove(fifo)
    os.mkfifo(fifo)
    wc = subprocess.Popen(f"wc -l < {fifo}", shell=True, stdout=subprocess.PIPE)
    out = subprocess.run(["qemu-arm", "-one-insn-per-tb", "-d", "exec,nochain", "-D", fifo, str(exe), *args], capture_output=True)
    n = int(wc.communicate()[0])
    os.remove(fifo)
    if out.returncode:
        raise RuntimeError(f"{exe} {out.returncode}")
    return n, out.stdout


def main():
    W.mkdir(parents=True, exist_ok=True)
    x = np.frombuffer((sorted((HERE / "_work/corpus").glob("en_*.wav"))[0]).read_bytes()[44:], np.int16)
    raw = W / "in.raw"
    np.tile(x, 1 + 160 * 700 // x.size)[:160 * 700].tofile(raw)
    m, rows = HERE / "bench/cost_main.c", []
    gcc = CSKY + "gcc"
    link = ["--specs=nosys.specs", "-Wl,--gc-sections"]
    sh([gcc, *CK, *CF, *link, "-DCFG=0", m, "-o", W / "none.elf"])
    base = size(W / "none.elf")
    for name, cfg, lib in JOBS + VIT:
        src, fl = lib() if lib else ([], [])
        inc = [f for f in fl if f.startswith("-I")]
        tag = lib.__name__ if lib else "none"
        co, ao = objs("csky-" + tag, gcc, CK, src, fl), objs("arm-" + tag, "arm-linux-gnueabi-gcc", ARM, src, fl)
        bits = W / f"bits{cfg}"
        for enc in ((1, 0) if lib else (0,)):
            d = [f"-DCFG={cfg}", f"-DENC={enc}"]
            e = W / f"c{cfg}{enc}.elf"
            sh([gcc, *CK, *CF, *link, *d, *inc, m, *co, "-lm", "-o", e])
            t = [a - b for a, b in zip(size(e), base)]
            n = {}
            for fr in (0, FR):
                x = W / f"a{cfg}{enc}{fr}"
                sh(["arm-linux-gnueabi-gcc", "-static", *ARM, *CF, "-Wl,--gc-sections,--wrap=malloc,--wrap=calloc", "-DINPUT_FILES", f"-DFRAMES={fr}", *d, *inc, m, *ao, "-lm", "-o", x])
                n[fr], out = insns(x, [raw, bits])
            if enc:
                bits.write_bytes(sh(["qemu-arm", W / f"a{cfg}{enc}{FR}", raw, bits, "w"]))
            heap, stack = map(int, out.split())
            rows.append({"name": name, "op": "encode" if enc else "decode", "csky_text": t[0], "csky_data": t[1], "csky_bss": t[2], "heap_state": heap,
                         "arm_stack_painted": stack, "arm_insn": (n[FR] - n[0]) // FR})
            print(rows[-1], flush=True)
    (HERE / "results/cost_extra.json").write_text(json.dumps({"label": "HOST: CK803S link sizes; ARM figures are a PROXY", "rows": rows}, indent=1))


main()
