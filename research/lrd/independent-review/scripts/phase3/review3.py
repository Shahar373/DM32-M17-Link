"""Where things are. LRD_S2P3 = research/lrd/signal-lab/phase3 of S2's 1ee6e93 (git worktree or git archive), read only except its own _work folder.
LRD_WORK = a folder outside the repository for builds. Everything here is SIMULATION or HOST; no radio."""
import json, os, pathlib, sys
P3 = pathlib.Path(os.environ["LRD_S2P3"]).resolve(); LAB = P3.parent
HERE = pathlib.Path(__file__).resolve().parent; REVIEW = HERE.parent.parent
WORK = pathlib.Path(os.environ.get("LRD_WORK", "/tmp/lrd-review")); WORK.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(P3/"experiments"), str(P3/"native"), str(P3/"tests"), str(LAB/"phase2"), str(LAB/"src"), str(REVIEW/"scripts")]
import numpy as np
V = "k9-tight"; PAIR = 7654321
def save(name, rows, label="SIMULATION", **k):
    (REVIEW/"results"/f"phase3_{name}.json").write_text(json.dumps(dict(label=label, s2="1ee6e93", **k, rows=rows), indent=1, ensure_ascii=False)+"\n")
def rng(*s): return np.random.default_rng([*s])
def info_of(r, bits): return r.integers(0, 2, bits-24).astype(np.uint8)
def number(info, high=0): return 32*high+int("".join(map(str, info[3:8])), 2)       # the message carries the low five bits of its number
def burst(fmt, info, pair, msg, r, cn0=40, tail=.4, lead=.6):
    import build as B; from sim import R, receive, wave, spread; import station as ST
    return receive(R.Channel(cn0, **spread(r)).apply(wave(B.tones(ST.FORMATS, fmt, info, pair, msg)), r, lead, tail), None, r)
