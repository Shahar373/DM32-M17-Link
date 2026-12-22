#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Speech through codec + framing + channel (SIMULATION), 16 clips (8 per language, 4 per gender in each):
  bits     how much each bit position matters: log-spectral distance when only that bit is wrong in 1 frame of 8
  uniform  STOI against a uniform bit error rate, no coding, no frame dropping
  channel  STOI over C/N0 for M17 with Codec2 3200 and the HD framings, DM32 receiver, static and 4 Hz Rayleigh
Output: results/voice_channel.json"""
import json, os, sys
from multiprocessing import Pool
from pathlib import Path
for _v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ.setdefault(_v, "1")
import numpy as np
HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from hdlab import codecs as K  # noqa: E402
from hdlab.voiceframe import SCHEMES  # noqa: E402
from hdlab.wave import Wave, run  # noqa: E402
from fp21.cli import align, f, load_audio, simulate_tx  # noqa: E402

W = Wave("chip", 4800, 4, 2400, "rrc", .2)
CH = {"m17_3200": ("codec2_3200_fx", 30), "imbe_uep_k7": ("imbe_4400", 40), "amr475_uep_k7": ("amr_4750", 40), "imbe_p25": ("imbe_4400", 10)}   # scheme -> codec, error limit


def bits_of(fr, n):
    return np.stack([np.unpackbits(np.frombuffer(x, np.uint8))[:n] for x in fr])


def frames_of(b):
    return [np.packbits(x).tobytes() for x in b]


def pick():
    c = json.loads((HERE / "results/clips.json").read_text(encoding="utf-8"))
    out = []
    for lang in ("he", "en"):
        for g in sorted({x["gender"] for x in c}):
            out += [x for x in c if x["lang"] == lang and x["gender"] == g][:4]
    return out


def lsd(a, b):
    s = lambda x: 20 * np.log10(np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(x, 256)[::80] * np.hanning(256))) + 1e-3)  # noqa: E731
    A, B = s(a), s(b)
    act = A.max(1) > A.max() - 40
    return float(np.sqrt(((A - B)[act] ** 2).mean(1)).mean())


def through(scheme, fr, rng, cn0, dop):
    s = SCHEMES[scheme]
    codec, lim = CH[scheme]
    b = bits_of(fr, s.codec_bits)
    b = b[:len(b) // 2 * 2]
    v = b.reshape(len(b) // 2, -1)
    L, _ = run(s.encode(v, rng.integers(0, 2, (len(v), s.sig)).astype(np.uint8)).ravel(), W, cn0, rng, "dm32", doppler=dop)
    v2, _, e = s.decode(L.reshape(len(v), 368))
    out = frames_of(v2.reshape(-1, s.codec_bits))
    for i in np.flatnonzero(e > lim):
        out[2 * i] = out[2 * i + 1] = None
    return out, float((e > lim).mean())


def job(a):
    from pystoi import stoi
    c, part = a
    x = load_audio(HERE / "_work/corpus" / f"{c['id']}.wav")
    pcm = simulate_tx(x)
    ref = x[:pcm.size]
    st = lambda y: float(stoi(ref[:y.size], align(ref[:y.size], y), 8000))  # noqa: E731
    seed = int.from_bytes(c["id"].encode()[-3:], "big")
    rows = []
    for name in ("codec2_3200_fx", "imbe_4400", "amr_4750"):
        k = K.CODECS[name]()
        fr = k.encode(pcm)
        n = k.bits
        b, clean = bits_of(fr, n), f(k.decode(fr))
        if part == "bits":
            for i in range(n):
                q = b.copy()
                q[(i % 8)::8, i] ^= 1
                rows.append({"part": part, "codec": name, "bit": i, "lsd": round(lsd(clean, f(k.decode(frames_of(q)))), 3)})
        elif part == "uniform":
            for ber in (0, .001, .003, .01, .02, .05):
                g = np.random.default_rng(seed)
                rows.append({"part": part, "codec": name, "ber": ber, "stoi": st(f(k.decode(frames_of(b ^ (g.random(b.shape) < ber)))))})
        else:
            for s, (cn, _) in CH.items():
                if cn == name:
                    for d, cs in ((0, (43, 44, 45, 46, 47, 48, 50)), (4, (48, 54, 60))):
                        for cn0 in cs:
                            y, drop = through(s, fr, np.random.default_rng([seed, cn0]), cn0, d)
                            rows.append({"part": part, "scheme": s, "cn0": cn0, "doppler": d, "stoi": st(f(k.decode(y))), "dropped": drop})
    return [r | {"lang": c["lang"]} for r in rows]


if __name__ == "__main__":
    P = pick()
    with Pool(4) as p:
        rows = [r for q in p.imap(job, [(c, "bits") for c in P[::4]] + [(c, k) for c in P for k in ("uniform", "channel")]) for r in q]
    out = {"label": "SIMULATION", "clips": [c["id"] for c in P]}
    m = lambda **k: [r for r in rows if all(r.get(a) == b for a, b in k.items())]  # noqa: E731
    mean = lambda q, f: round(float(np.mean([r[f] for r in q])), 4)  # noqa: E731
    out["bits"] = {c: [mean(m(part="bits", codec=c, bit=i), "lsd") for i in range(1 + max(r["bit"] for r in m(part="bits", codec=c)))] for c in ("codec2_3200_fx", "imbe_4400", "amr_4750")}
    out["uniform"] = [{"codec": c, "ber": b, "stoi": mean(m(part="uniform", codec=c, ber=b), "stoi")} for c in out["bits"] for b in (0, .001, .003, .01, .02, .05)]
    out["channel"] = [{"scheme": s, "cn0": c, "doppler": d, "stoi": mean(q, "stoi"), "dropped": mean(q, "dropped"), "stoi_he": mean([r for r in q if r["lang"] == "he"], "stoi"),
                       "stoi_en": mean([r for r in q if r["lang"] == "en"], "stoi")} for s in CH for d in (0, 4) for c in (43, 44, 45, 46, 47, 48, 50, 54, 60)
                      if (q := m(part="channel", scheme=s, cn0=c, doppler=d))]
    (HERE / "results/voice_channel.json").write_text(json.dumps(out, indent=1))
    for c, v in out["bits"].items():
        print(c, " ".join(f"{x:.1f}" for x in v))
    for c in out["bits"]:
        print("uniform", c, [(r["ber"], r["stoi"]) for r in out["uniform"] if r["codec"] == c])
    for s in CH:
        for d in (0, 4):
            print(f"{s:14}{d}", *(f"{r['cn0']}:{r['stoi']:.3f}/{r['dropped']:.2f}" for r in out["channel"] if r["scheme"] == s and r["doppler"] == d))
