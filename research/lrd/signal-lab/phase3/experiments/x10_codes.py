# SPDX-License-Identifier: MIT
"""The codes alone: 448 bits on 1190 four-tone symbols whose energies are drawn directly (time and carrier known, level known), decoded by the C decoders of each variant and by the
firmware's own K = 7 decoder, unchanged. Differences between codes of tenths of a dB need thousands of messages; whole waveforms cannot give those. SIMULATION
x10_codes.py [messages a level] -> codes.csv"""
import ctypes as C
import functools
import subprocess
import sys
import time

from sim import B, curve, np, run, save, show
from scipy.special import i0e

SHA = "65a1c43be753d1ff9fbc35ad237a298e229f4158"                       # integration/field-preview-3.1, read only
TREE = "firmware/rf_tree/core/m17hd/"
VARIANTS = ("k9-deep", "k9", "k9-48", "k9-tight", "k9-half", "k9-half-48", "k7", "k7-48", "k7-half", "firmware K7, two blocks")
N = 1190


@functools.cache
def firmware():
    """m17hd_code.c as it is in FP3.1, for this computer. It decodes blocks of 368 coded bits with a tail of six zeros: 448 bits take two of them"""
    d = B.WORK / f"m17hd-{SHA[:8]}"
    if not (d / "hd.so").exists():
        d.mkdir(parents=True, exist_ok=True)
        for f in ("m17hd_code.c", "m17hd.h"):
            (d / f).write_bytes(subprocess.run(["git", "show", f"{SHA}:{TREE}{f}"], cwd=B.HERE, capture_output=True, check=True).stdout)
        (d / "config.h").write_text("#define CONFIG_M17LINK_HD_RX 1\n#define CONFIG_M17LINK_HD_DATA 1\n")
        subprocess.run(["cc", "-O2", "-w", "-shared", "-fPIC", f"-I{d}", "-o", str(d / "hd.so"), str(d / "m17hd_code.c")], check=True)
    return C.CDLL(str(d / "hd.so"))


def hd_places(info=230, keep=368):
    """For each coded bit that is sent: its number among the 2 x info of the code, and its place in the block"""
    acc = k = at = 0
    out = []
    for i in range(2 * info):
        acc += keep
        if acc >= 2 * info:
            acc -= 2 * info
            out.append((i, at))
            at += 137 + (184 if k & 1 else 0)
            at -= 368 if at >= 368 else 0
            k += 1
    return np.array(out)


def hd_encode(u):
    o = []
    for b in u.reshape(2, 224):
        r = 0
        c = []
        for x in np.r_[b, np.zeros(6, np.uint8)]:
            r |= int(x) << 6
            c += [bin(r & 0x79).count("1") & 1, bin(r & 0x5b).count("1") & 1]
            r >>= 1
        p = hd_places()
        w = np.zeros(368, int)
        w[p[:, 1]] = np.array(c)[p[:, 0]]
        o.append(w)
    return np.concatenate(o)


def job(a):
    v, cn0, seed, n = a
    r = np.random.default_rng([seed, int(cn0 * 100)])
    es = 10 ** ((cn0 - 10 * np.log10(50)) / 10)
    hd = v[0] == "f"
    bad = 0
    if not hd:
        l = B.lib(v)
    for _ in range(n):
        u = r.integers(0, 2, 448).astype(np.uint8)
        c = hd_encode(u) if hd else np.asarray(ENC[v](u)).astype(int)
        order = np.argsort(np.arange(c.size) * .6180339887498949 % 1., kind="stable")
        at = np.resize(order, 2 * N)
        s = c[at].reshape(N, 2)
        t = s[:, 0] * 2 + (s[:, 0] ^ s[:, 1])
        e = np.abs((r.normal(size=(N, 4)) + 1j * r.normal(size=(N, 4))) * np.sqrt(.5) + np.sqrt(es) * (np.arange(4) == t[:, None])) ** 2
        x = 2 * np.sqrt(es * e)
        q = np.log(i0e(x)) + x
        la = np.logaddexp(q[:, 0], q[:, 1]) - np.logaddexp(q[:, 2], q[:, 3])
        lb = np.logaddexp(q[:, 0], q[:, 3]) - np.logaddexp(q[:, 1], q[:, 2])
        L = np.zeros(c.size)
        np.add.at(L, at, np.trunc(4 * np.c_[la, lb].ravel()))
        L = np.clip(L, -127, 127).astype(np.int8)
        if hd:
            g = []
            for i in (0, 368):
                b, w = np.zeros(48, np.uint8), C.create_string_buffer(8192)
                y = L[i:i + 368].copy()
                firmware().m17hd_viterbi(w, y.ctypes.data_as(C.c_void_p), 230, 368, b.ctypes.data_as(C.c_void_p))
                g.append(np.unpackbits(b)[:224])
            bad += (np.concatenate(g) != u).any()
        else:
            b = np.zeros(56, np.uint8)
            l.h_viterbi(L.ctypes.data_as(C.c_void_p), 448, b.ctypes.data_as(C.c_void_p))
            bad += (np.unpackbits(b) != u).any()
    return bad


def _encoders():
    from sim import mode
    return {v: mode(N, 448, B.code_of(v)).fec.encode for v in VARIANTS if v[0] == "k"}


ENC = _encoders()

if __name__ == "__main__":
    n, t0 = int(sys.argv[1]) if len(sys.argv) > 1 else 2000, time.time()
    firmware()
    for v in ENC:
        B.lib(v)
    lv = (19.6, 20., 20.4, 20.8, 21.2, 21.8)
    jobs = [(v, c, s, 50) for v in VARIANTS for c in lv for s in range(n // 50)]
    o, rows = run(job, jobs, 1), []
    for v in VARIANTS:
        p = {c: 1 - sum(x for j, x in zip(jobs, o) if j[:2] == (v, c)) / (n // 50 * 50) for c in lv}
        th = curve(list(p), list(p.values()), n)
        rows.append(dict(code=v, decoded90_dbhz=th[0], lo=th[1], hi=th[2], shares=" ".join(f"{c:g}:{x:.3f}" for c, x in p.items()), messages_a_level=n // 50 * 50))
    base = next(r["decoded90_dbhz"] for r in rows if r["code"] == "k9")
    for r in rows:
        r["against_k9_db"] = r["decoded90_dbhz"] - base
    save("codes", rows, t0)
    show([{k: r[k] for k in ("code", "decoded90_dbhz", "lo", "hi", "against_k9_db", "shares")} for r in rows])
