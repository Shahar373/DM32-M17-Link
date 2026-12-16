# Spot-check of the Phase 22B limiter study: production ceiling 28000 ("existing") vs 16000 ("miclimit_16k"),
# loud/shout levels, steps 5 and 10, both synthetic voices, radio-fx codecs only. HOST, SYNTHETIC. Worktree untouched.
import sys, time
sys.path.insert(0, sys.argv[1] + "/research/audio-lab/phase22b")
import run_22b as R
import numpy as np
t0 = time.time()
for iname, kw in R.ITEMS.items():
    clean = R.corpus.synth_speech(5, level_db=-20, **kw)
    for lname in ("normal", "loud", "shout"):
        raw = R.raw_mic(clean, R.RAW_LEVELS[lname])
        for step in (5, 10):
            q8 = R.rfdsp.m17_gain_q8(step)
            line = []
            for ch in ("existing", "miclimit_16k"):
                pcm, _ = R.rfdsp.apply_chain(ch, raw, q8)
                for m in (3200, 1600):
                    r = R._codec_metrics(clean[: pcm.size], pcm, m, "radio-fx", 0)
                    line.append(f"{ch[:8]}/{m}: stoi {r.get('stoi')} clip% {r.get('out_clip_pct')}")
            print(iname, lname, step, " | ".join(line), flush=True)
print("seconds", round(time.time() - t0, 1))
