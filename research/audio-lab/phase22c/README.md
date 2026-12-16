# Phase 22C audio lab: start-up click and limiter ceiling

HOST (x86-64) studies on SYNTHETIC inputs only. Nothing here touches a radio, a microphone, an SDR or the network, and
nothing changes a codec source, a golden vector, `firmware/upstream.lock` or the production limiter.

| file | what |
|---|---|
| `click_study.c`, `build_click_study.sh` | Task A tool: encodes/decodes raw PCM with c2fx 1.0.0 (3200) and c2x1600 (1600) as the firmware calls them; decode variants drop, replace or prepend whole frames, or prime the decoder |
| `click_study.py` | Task A driver: generates the inputs, runs the tool, writes `click_results.json` and `CLICK_RESULTS.md` |
| `build_native_lab.sh` | builds the audio lab's unchanged native backend (`tools/audio-lab/native`) into `build/native` |
| `limiter_study.py` | Task B driver: limiter ceilings 28000 / 24000 / 20000 / 16000 / 12000 through both radio codecs; writes `limiter_results.json` and `LIMITER_RESULTS.md` |

`build/` is git-ignored (top-level `build/` rule): binaries, the native library, a symlink to the c2fx sources and the
temporary PCM files live there.

## Prerequisites

- gcc, CMake, Python 3 with `numpy`, `scipy`, `pystoi` (`pip install numpy scipy pystoi`; pystoi is optional, the
  lab's own STOI is always computed).
- The c2fx 1.0.0 sources (d0b42dc): taken from the pinned RadioFoundry tree at `firmware/_work/pr/third_party/c2fx`
  when it exists (`tools/audio-lab/fetch_rf_reference.sh`), else from `research/codec2/_work/c2fx`
  (`research/codec2/fetch.sh`). Either path can be passed as the first argument of both build scripts.
  c2x1600 comes from `research/codec2/c2x1600/`.

## Rerun

From the repository root:

```sh
# Task A: start-up click (about 2 s)
research/audio-lab/phase22c/build_click_study.sh
python3 research/audio-lab/phase22c/click_study.py

# Task B: limiter ceilings (about 75 s, no subsampling)
research/audio-lab/phase22c/build_native_lab.sh
AUDIOLAB_NATIVE=$PWD/research/audio-lab/phase22c/build/native/libaudiolab_native.so \
    python3 research/audio-lab/phase22c/limiter_study.py
```

`limiter_study.py` sets `AUDIOLAB_NATIVE` to that path itself when it is not set. Both drivers accept `--md-only` to
rewrite the Markdown report from the existing JSON. All inputs are seeded, so reruns give the same numbers.

Task B reuses `research/audio-lab/phase22b/run_22b.py` (raw-mic model, voices, the Phase 22B codec metrics) and
`tools/audio-lab/audiolab/rfdsp.py` (the bit-exact Python port of RadioFoundry's hpf1 + miclimit, with the ceiling as
a parameter). It first reproduces Phase 25.1's `limiter_spot.py` against `phase22b/results/limiter.json`, and checks
the Python chain against RadioFoundry's C (`librfdsp_ref`, built when the RadioFoundry tree is present).

## Results

- `CLICK_RESULTS.md`: the 1600 start-up click comes from the encoder's all-zero frame 0 (its LSP indices alone);
  3200 has none; remedies compared.
- `LIMITER_RESULTS.md`: measured tables first, recommendations in a separate section.
