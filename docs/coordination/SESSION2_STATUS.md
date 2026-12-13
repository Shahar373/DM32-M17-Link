<!-- SPDX-License-Identifier: MIT -->
# Session 2 status: firmware core, DSP, Codec 2, performance

Branch `claude/gracious-curie-y7kgt7` (from `codex/c1a-timing` at `8d7c583`). Not merged anywhere. No radio was
touched, nothing was transmitted, no binary was published.

| Phase | Work | Status |
|---|---|---|
| F1 | Baseline: built daily, experimental, c1a, rx-only at `8d7c583`; recorded sizes and hashes; host suites pass | BUILD_VERIFIED |
| F2 | Diagnostic audit: found the `m17_cal` reply truncation (1,253 of 1,002 bytes) that cut off bench keys; listed hypotheses H1-H5 | CONFIRMED (code + host test) |
| F3 | Profiling: `m17_c16` view (own vs stolen time, steal-by task, measured tick rate, cold/warm, halves, percentiles, misses, histogram); gate unchanged | BUILD + HOST verified; **radio reading needed** |
| F4 | Codec 2: golden gate (4 digests, 3 build variants); 2 bit-exact experiments rejected on evidence; FFT-in-RAM A/B profile | HOST verified; no speed-up shipped |
| F5 | RTOS: `audio` and `dmr` both priority 5 with time slicing (H1); no priority changed without radio evidence | code reading |
| F6 | Memory: release RAM +24 B; stacks unchanged; 82 % candidates listed, none applied | BUILD verified |
| F7 | DATA ONLY: path traced; 240-frame unit test; CAN pitfall documented; tail-cut bug fixed | HOST + SIMULATION verified |
| F8 | Backend API: TNC status extension CR-003..006; host-stream status hooks | BUILD + HOST verified |
| F9 | Hardware package: NEXT_HARDWARE_TEST.md at `fef59f1` | ready, not run |

## Commits

| Commit | Content |
|---|---|
| `f758e3e` | overlay 0100 (C1a breakdown), 0101, CR-003..006, golden gate |
| `7d4e5a3` | overlay 0102 and profile `m17link-c1a-ramfft` |
| `fef59f1` | encryption refusal code for streams; `tnc_status.py` |
| (docs) | this documentation set, DATA ONLY unit test |

## Images at `fef59f1` (local builds; c2fx linked: not for distribution)

| Profile | Flash | RAM | SHA-256 |
|---|---|---|---|
| m17link-c1a | 664,244 | 182,136 (86.13 %) | `c03fd29a6761bf9e351bdc2fa01f7558cf1f3a1d9a439b5e80ea0d99294f976e` |
| m17link-c1a-ramfft | 664,240 | 86.68 % | `2dc9f39742944781ca94d240e24b5296ea4ea5f1905eb07e47f0089bafe8f0b1` |
| m17link-daily | 660,784 | 181,640 (85.90 %) | `475195dd441e9997c1e2e9d014b2f25e381d355dd775cf68c2c5b3cd1c53f9b9` |
| m17link-experimental | 660,788 | 181,640 | `8b7d333797198169674a598866e98cc37407eda7db1c6a9f2f98bad4c5fc0e9b` |
| daily-rx-only | 585,476 | 172,808 (81.72 %) | `c04b8b486bd66c95dae9a2ffa775ee0b325901ebcc47fe50ed047bd058ac48f4` |

Note: the DATA ONLY unit test was added after `fef59f1`; it changes no firmware source, so the images above stay
valid for the hardware package.

## Open

- C1a cause: waits for the radio (NEXT_HARDWARE_TEST.md).
- RAM 85.90 %: above the 82 % aspiration; needs heap and ring high-water readings first.
- Known warning (pre-existing, not Session 2): `m17l_rf_glue.c:306 -Wformat-truncation`.
