#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Codec comparison without a channel (HOST; the DM32 microphone chain is SIMULATED by the audio lab's port of it).

Every clip goes through the simulated DM32 transmit chain, then each codec. STOI and ESTOI against the clean source; character error
rate of a speech recogniser (Whisper large-v3-turbo, a machine listener). Resumable: recogniser results are cached by content.
  codec_eval.py            all objective metrics, then the recogniser
  codec_eval.py --no-asr   objective metrics only
  codec_eval.py --report   results/codec_metrics.json -> results/codec_tables.md"""
import argparse, hashlib, json, os, sys, time
from multiprocessing import Pool
from pathlib import Path

for _v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ.setdefault(_v, "1")      # one BLAS thread per worker process
import numpy as np

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "research" / "fp21-audio-quality")]
from hdlab import codecs as K  # noqa: E402
from fp21.cli import align, f, i16, load_audio, simulate_tx  # noqa: E402
from evaluate import asr_counts  # noqa: E402  (the FP2.1 study's own scoring)

# in order of importance: the run may be stopped, and the report uses the conditions that are complete
ASR = ["codec2_3200_fx", "imbe_4400", "amr_4750", "codec2_3200_float", "tx_no_codec"]
ASR2 = ["amr_5900", "source", "mbe_2400", "opus_6000", "opus_12000", "speex_5950"]
NOISY = ["codec2_3200_fx", "imbe_4400", "amr_4750"]
SNR_DB = 10.0


def babble(audio, ids, i, x):
    o = [audio[k] for k in ids if k != ids[i]]
    b = sum(np.resize(np.roll(o[(i * 7 + 11 * k) % len(o)], 7000 * k), x.size) for k in range(6))
    return b * np.sqrt(np.mean(x ** 2) / np.mean(b ** 2)) * 10 ** (-SNR_DB / 20)


def signals(x, noise):
    pcm, npcm = simulate_tx(x), simulate_tx(x + noise)
    out = {"source": x[:pcm.size], "tx_no_codec": f(pcm), "noisy:tx_no_codec": f(npcm)}
    for name, mk in K.CODECS.items():
        c = mk()
        out[name] = f(c.decode(c.encode(pcm)))
        if name in NOISY:
            out["noisy:" + name] = f(c.decode(c.encode(npcm)))
    return {k: v if k == "source" else align(out["source"], v) for k, v in out.items()}


def objective(job):
    from pystoi import stoi
    c, x, noise = job
    s, rows = signals(x, noise), []
    for k, y in s.items():
        r = {"clip": c["id"], "lang": c["lang"], "gender": c["gender"], "condition": k}
        if k != "source":
            r["stoi"] = round(float(stoi(s["source"], y, 8000)), 4)
            r["estoi"] = round(float(stoi(s["source"], y, 8000, extended=True)), 4)
        rows.append(r)
    return c["id"], {k: v.astype(np.float32) for k, v in s.items()}, rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-asr", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--all", action="store_true", help="every recogniser condition (hours on 4 cores)")
    ap.add_argument("--threads", type=int, default=4)
    a = ap.parse_args()
    dst = HERE / "results" / "codec_metrics.json"
    if a.report:
        return report(json.loads(dst.read_text()))
    clips = json.loads((HERE / "results" / "clips.json").read_text(encoding="utf-8"))
    ids = [c["id"] for c in clips]
    audio = {i: load_audio(HERE / "_work" / "corpus" / f"{i}.wav") for i in ids}
    rows, sig = [], {}
    with Pool(4) as pool:
        jobs = [(c, audio[c["id"]], babble(audio, ids, i, audio[c["id"]])) for i, c in enumerate(clips)]
        for cid, s, r in pool.imap(objective, jobs):
            sig[cid] = s
            rows += r
    print(f"objective metrics done: {len(rows)} rows", flush=True)
    by = {(r["clip"], r["condition"]): r for r in rows}
    cache_p = HERE / "_work" / "asr.jsonl"
    cache = {(d := json.loads(l)).pop("key"): d for l in cache_p.read_text().splitlines()} if cache_p.exists() else {}
    todo = ASR[:3] + ["noisy:" + n for n in NOISY[:2]]      # clean: all clips; noisy: every second clip. ASR[3:], ASR2: only with --all
    if a.all:
        todo += ASR[3:] + ["noisy:" + NOISY[2]] + ASR2
    if not a.no_asr:
        from faster_whisper import WhisperModel
        m = WhisperModel("large-v3-turbo", device="cpu", compute_type="int8", cpu_threads=a.threads, download_root=str(HERE / "_work" / "models"))
    t0 = time.time()
    for n, cond in enumerate(todo):
        for c in clips[::2] if cond.startswith("noisy:") else clips:
            y = np.asarray(sig[c["id"]][cond], np.float64)
            key = f"{c['id']}|{cond}|" + hashlib.sha256(i16(np.clip(y, -1, 1)).tobytes()).hexdigest()[:16]
            if key not in cache and not a.no_asr:
                cache[key] = asr_counts(m, y, c["lang"], c["text"])
                with cache_p.open("a") as fh:
                    fh.write(json.dumps({"key": key} | cache[key]) + "\n")
            by[c["id"], cond].update(cache.get(key, {}))
        print(f"{n + 1}/{len(todo)} {cond} {time.time() - t0:.0f} s", flush=True)
        dst.write_text(json.dumps({"label": "HOST, transmit chain SIMULATED", "asr": "faster-whisper large-v3-turbo int8", "noisy_snr_db": SNR_DB,
                                   "rows": rows}))
    return report({"rows": rows})


def boot(d, n=4000):
    d = np.asarray(d, float)
    g = np.random.default_rng(1)
    m = d[g.integers(0, d.size, (n, d.size))].mean(1)
    return d.mean(), *np.quantile(m, [.025, .975])


def report(data):
    rows = data["rows"]
    conds = list(dict.fromkeys(r["condition"] for r in rows))
    get = {(r["clip"], r["condition"]): r for r in rows}
    clips = list(dict.fromkeys(r["clip"] for r in rows))
    cer = lambda c, k: 100 * min(1.0, get[c, k]["ce"] / get[c, k]["cn"])  # noqa: E731  (capped: a recogniser that invents text)
    out = ["# Codec comparison (generated by bench/codec_eval.py)", "",
           "HOST; transmit chain SIMULATED. Mean over clips. CER: machine listener, %, capped at 100 per clip.", "",
           "| condition | STOI he | STOI en | ESTOI he | ESTOI en | CER he | CER en |", "|---|---:|---:|---:|---:|---:|---:|"]
    summ = {}
    for k in conds:
        cell = []
        for q in ("stoi", "estoi"):
            for lang in ("he", "en"):
                v = [get[c, k][q] for c in clips if c[:2] == lang and q in get[c, k]]
                cell.append(f"{np.mean(v):.3f}" if v else "-")
        for lang in ("he", "en"):
            v = [cer(c, k) for c in clips if c[:2] == lang and "ce" in get[c, k]]
            cell.append(f"{np.mean(v):.1f}" if v else "-")
        out.append(f"| {k} | " + " | ".join(cell) + " |")
        summ[k] = cell
    out += ["", "## Paired difference to codec2_3200_fx (95 % bootstrap interval over clips)", "",
            "| condition | dSTOI he | dSTOI en | dCER he | dCER en |", "|---|---:|---:|---:|---:|"]
    diffs = {}
    for k in conds:
        base = "noisy:codec2_3200_fx" if k.startswith("noisy:") else "codec2_3200_fx"
        if k in ("source", base):
            continue
        cell, d = [], {}
        for lang in ("he", "en"):
            v = [get[c, k]["stoi"] - get[c, base]["stoi"] for c in clips if c[:2] == lang]
            m, lo, hi = boot(v)
            d["dstoi_" + lang] = [m, lo, hi]
            cell.append(f"{m:+.3f} [{lo:+.3f}, {hi:+.3f}]")
        for lang in ("he", "en"):
            v = [cer(c, k) - cer(c, base) for c in clips if c[:2] == lang and "ce" in get[c, k] and "ce" in get[c, base]]
            if v:
                m, lo, hi = boot(v)
                d["dcer_" + lang] = [m, lo, hi]
                cell.append(f"{m:+.1f} [{lo:+.1f}, {hi:+.1f}]")
            else:
                cell.append("-")
        diffs[k] = d
        out.append(f"| {k} | " + " | ".join(cell) + " |")
    (HERE / "results" / "codec_tables.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    (HERE / "results" / "codec_summary.json").write_text(json.dumps(diffs, indent=1))
    print("\n".join(out))


if __name__ == "__main__":
    sys.exit(main())
