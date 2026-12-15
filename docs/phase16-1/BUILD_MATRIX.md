<!-- SPDX-License-Identifier: MIT -->
# Build matrix (Phase 16.1F)

**Kind: BUILD and STATIC ANALYSIS.** Every profile in `firmware/scripts/build_profiles.sh` was built from a clean tree
at commit `c037782` with `python3 tools/fwmatrix/profile_matrix.py --build --out docs/phase16-1/data/final_matrix.json`.
No image was flashed, and none is published or committed.

- RadioFoundry: main `606f3fe` + PR 1593 `56417e3e` (unchanged pin). Toolchain: csky-elf-gcc 14.2.0 (digest-checked).
- **20 of 20 profiles built, 0 warnings, 0 errors.** Every profile passes the static stack check ("every task fits").
- "Checks" counts the link checks `build_profiles.sh` printed as OK for that profile: TX guard or RX-only proof, KISS,
  Codec 2 1600, `m17_csma`, `m17_stack`, the lean set, no simulator code, no prototypes.
- The baseline at `4f93987` is in [data/baseline_matrix.json](data/baseline_matrix.json), and the differences are in
  [MEMORY_COMPARISON.md](MEMORY_COMPARISON.md).

| Profile | Built | Warnings | Flash (B) | RAM (B) | Stack check | Least free task | Checks OK | SHA-256 (first 16) |
|---|---|---:|---:|---:|---|---|---:|---|
| m17link-lean | yes | 0 | 643,304 | 164,584 | fits | prvIdleTask 120 | 9 | `3f14477d2dbf26dc` |
| m17link-lean-net | yes | 0 | 670,864 | 172,648 | fits | prvIdleTask 120 | 9 | `2d0fa13f01f055e0` |
| m17link-integration | yes | 0 | 759,500 | 184,448 | fits | prvIdleTask 120 | 8 | `011e6de334561a36` |
| m17link-daily | yes | 0 | 684,104 | 183,640 | fits | prvIdleTask 120 | 8 | `f801346d46264f2e` |
| m17link-experimental | yes | 0 | 760,032 | 184,448 | fits | prvIdleTask 120 | 8 | `cd494b936072f975` |
| m17link-c1a | yes | 0 | 687,564 | 184,136 | fits | prvIdleTask 120 | 8 | `edb11c8dc92d3946` |
| m17link-c1a-ramfft | yes | 0 | 687,560 | 185,296 | fits | prvIdleTask 120 | 9 | `3b6337adb1eb25a2` |
| m17link-msg-long | yes | 0 | 684,464 | 186,560 | fits | prvIdleTask 120 | 8 | `bb80e93b01a94ed9` |
| daily-rx-only | yes | 0 | 587,540 | 172,368 | fits | prvIdleTask 120 | 6 | `eb61f22c59125cfc` |
| daily-rx-only-novoice | yes | 0 | 549,220 | 164,384 | fits | prvIdleTask 120 | 7 | `344b80f26b7b2088` |
| daily | yes | 0 | 597,592 | 172,712 | fits | prvIdleTask 120 | 4 | `f55852dc86597c03` |
| daily-no-kiss | yes | 0 | 582,880 | 166,704 | fits | prvIdleTask 120 | 3 | `f65e57fba3c54f0f` |
| daily-aprs | yes | 0 | 635,044 | 179,024 | fits | prvIdleTask 120 | 4 | `55f9b9d06032880e` |
| baseline | yes | 0 | 795,924 | 188,632 | fits | prvIdleTask 120 | 3 | `37c7afc2a4aadad1` |
| lab-rx-only | yes | 0 | 797,348 | 185,936 | fits | prvIdleTask 120 | 5 | `1a149c95cf55aa65` |
| m17-voice | yes | 0 | 813,420 | 192,064 | fits | prvIdleTask 120 | 3 | `45259dac0e80ca82` |
| m17-voice-packet | yes | 0 | 824,548 | 194,136 | fits | prvIdleTask 120 | 3 | `1d658206fcf3b786` |
| m17-full-exp | yes | 0 | 865,932 | 199,912 | fits | prvIdleTask 120 | 3 | `b8c7fc76d4accbd2` |
| m17link-daily-5b | yes | 0 | 597,816 | 172,848 | fits | prvIdleTask 120 | 5 | `967c2637cc0d50d1` |
| m17link-experimental-5b | yes | 0 | 648,348 | 179,200 | fits | prvIdleTask 120 | 6 | `98d3ac6a3055d863` |

## CI-equivalent checks run locally (same commands as `.github/workflows/ci.yml`)

| Step | Result |
|---|---|
| RX+TX images: `build_profiles.sh` for daily, integration, experimental, lean, lean-net (link checks) | pass |
| `m17link_preflight.py --rxtx --release-only` + `check_fw_report.py` for daily, integration, experimental | pass (GO) |
| Static stack check of the five RX+TX images | every task fits |
| ui ≥ 384 B in integration and experimental | 640 and 628 B |
| `stack_gate.py` with the raised `firmware/stack_floors.json` | pass (5/5) |
| LGPL relink kit for `m17link-daily` (relinked image identical) | pass; SHA `f801346d…`, the same as the matrix build |
| Offline preflight of the released `daily-rx-only-novoice` image | pass (GO) |
| RadioFoundry host tests with the overlays (`make -C firmware/_work/pr/tests/host run`) | pass (see [TEST_RESULTS.md](TEST_RESULTS.md)) |

## Building it yourself

Linux (Ubuntu 24.04) or WSL:

```bash
sh firmware/scripts/fetch_toolchain.sh
sh firmware/scripts/fetch_radiofoundry.sh
sh firmware/scripts/build_profiles.sh m17link-lean
```

Reproducibility across two checkouts is in
[REPRODUCIBILITY.md](REPRODUCIBILITY.md).
