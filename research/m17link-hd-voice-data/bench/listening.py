#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Blind, level-matched listening page, Hebrew and English -> listening/ (transmit chain and channel SIMULATED; nobody has rated it yet).
Speech: FLEURS (CC BY 4.0), see listening/ATTRIBUTION.md. Codecs other than those of the FP2.1 study are run here only to compare."""
import json, os, shutil, sys
from pathlib import Path
for _v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ.setdefault(_v, "1")
import numpy as np
HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE / "bench")]
from hdlab import codecs as K  # noqa: E402
from voice_channel import CH, through  # noqa: E402
from fp21 import page  # noqa: E402
from fp21.cli import align, f, load_audio, simulate_tx  # noqa: E402

SEC, NAME = 5.5, {"he": "Hebrew", "en": "English"}


def main():
    clips = json.loads((HERE / "results/clips.json").read_text(encoding="utf-8"))
    items, used = [], []
    for lang in ("he", "en"):
        for g in ("female", "male"):
            c = [x for x in clips if x["lang"] == lang and x["gender"] == g][-1]
            used.append(c)
            x = load_audio(HERE / "_work/corpus" / f"{c['id']}.wav")[:int(8000 * SEC)]
            pcm = simulate_tx(x)
            enc = {n: K.CODECS[n]().encode(pcm) for n in ("codec2_3200_fx", "imbe_4400", "amr_4750", "mbe_2400", "opus_12000")}
            sig = {"no codec": f(pcm)} | {n: f(K.CODECS[n]().decode(e)) for n, e in enc.items()}
            sig = {k: align(x[:pcm.size], v) for k, v in sig.items()}
            items.append({"id": f"{lang}-{g}-clean", "title": f"{NAME[lang]}, {g} speaker, no channel errors", "signals": sig})
            sig = {}
            for s in ("m17_3200", "imbe_uep_k7", "amr475_uep_k7"):
                n = CH[s][0]
                y, _ = through(s, enc[n], np.random.default_rng(46), 45.5, 0)
                sig[f"{s} at C/N0 45.5"] = align(x[:pcm.size], f(K.CODECS[n]().decode(y)))
            items.append({"id": f"{lang}-{g}-weak", "title": f"{NAME[lang]}, {g} speaker, weak signal", "signals": sig})
    out = HERE / "listening"
    shutil.rmtree(out, ignore_errors=True)
    page.build(items, out, "M17Link HD voice: blind comparison (simulated)", seed=20261222)
    h = (out / "index.html").read_text(encoding="utf-8").replace("fp21-ratings.json", "hd-voice-ratings.json")
    (out / "index.html").write_text(h, encoding="utf-8")
    (out / "ATTRIBUTION.md").write_text("# Speech source\n\nFLEURS (Google), CC BY 4.0, https://huggingface.co/datasets/google/fleurs. Clips, cut to 5.5 s, "
                                        "band-limited, coded and decoded by this project:\n\n" + "\n".join(f"- {c['id']}: `{c['source_file']}`, {c['split']}" for c in used)
                                        + "\n\nThe page and its key were made by `bench/listening.py`. Do not open `key.json` before rating.\n", encoding="utf-8")


main()
