<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: the audio interface with Session 2 (Phase 22C, PR #17)

Session 2 owns the audio self-test and codec diagnostics. Session 3 only **reads** what Session 2 publishes. Nothing in
overlay 1400 records, stores or sends audio.

## Two sources of audio figures

| Section | Source | Level | What |
|---|---|---|---|
| 51 `m17_diag_audio` | The voice engine's own counters: `m17VoiceGetCounts()`, and in 1600 builds `m17VoiceGet1600Counts()` | 2 | Underruns, overruns; in builds with `CONFIG_M17LINK_C2_1600`: codec, encode and decode time (avg, peak), late frames |
| 53 `m17_diag_atest` | PR #17's Audio Test: `ui_m17a_atest_kv()` | 2, and only in a build with `CONFIG_M17LINK_AUDIO_TEST` ≥ 1 | The 22 `atest.*` keys, unchanged |

Section 51's struct (`m17l_diag_audio_t`, interface version 1) keeps a `present` bit mask, so a field nobody fills is
shown as a dash, never as 0.

## Review of PR #17's telemetry (read only, PR head b97f769)

- `firmware/apps/m17l_atest.h`: `m17l_atest_tlm_t` version 1, 64 B on every target, and
  `void m17l_atest_kv(const m17l_atest_t *t, void (*kv)(void *ctx, const char *key, const char *value), void *ctx)`.
- `firmware/rf_tree/core/m17link/m17link_atest_ui.c`:
  `void ui_m17a_atest_kv(void (*kv)(void *ctx, const char *key, const char *value), void *ctx)` gives the radio's one
  Audio Test instance to that function. PR #17's integration request IR-22C-3 asks Session 3 to call it; section 53 does.
- The 22 keys, in order: `version level state mode play source last_error pool_bytes pool_used codec_last_us
  codec_max_us codec_avg_us saturated out_clipped underruns overruns blocks sessions cycles errors rec_ms cap_ms`.
- Named values the collector understands: state `disabled idle acquiring ready meter recording processing recorded
  playing stopping error`; last_error `none busy no_session no_mic no_memory codec empty timeout preempted state arg
  disabled`; mode `none alaw 3200 1600 pcm16`; play `original 3200 1600` (or `?`); source `mic test_signal`. An
  unknown name becomes `null` with a note, never an error.

## How section 53 is built

Under `M17L_DIAG_ATEST` (set by `config.h` when `CONFIG_M17LINK_DEVDIAG >= 2` and `CONFIG_M17LINK_AUDIO_TEST` is
non-zero), `m17link_devdiag_rf.c` declares `ui_m17a_atest_kv()` and calls it with a filter:

```c
m17l_diag_atest_begin(&out, t, seq);          // dat.built=1, dat.schema=1, dat.seq
ui_m17a_atest_kv(m17l_diag_atest_kv, &out);    // PR #17 calls back once per key
m17l_diag_atest_end(&out);                     // dat.keys, dat.dropped
```

The filter (`m17l_diag_atest_kv`, in `m17link_devdiag.c`) prints a line only if:

- the key is `atest.` plus one of the 22 names, and that name has not been printed yet in this reply;
- the value is 1 to 12 characters from `[0-9a-z_?]`.

Anything else is dropped and counted (`dat.dropped`, saturating at 255). So a future change in PR #17 cannot make
section 53 print a new or malformed key, an `=`, a newline or a long string.

In a build without the Audio Test, or below level 2, section 53 does not exist and `ui_m17a_atest_kv()` is not
referenced, so overlay 1400 never needs overlay 1300 to link.

## Compatibility evidence

| Check | Kind | Result |
|---|---|---|
| The 22 names in the C filter, in the collector (`ATEST_KEYS`) and in PR #17 match | HOST | pass (`test_devdiag.py`) |
| All 22 keys at their widest values fit one reply | HOST | 608 B of 1024 |
| Hostile inputs (repeat, unknown key, `mem.*`, too long, `=`, empty, newline, NULL) | HOST | 1 kept, 9 dropped, as intended |
| PR #17's real `m17l_atest.c` (level 1, zeroed instance) through the filter | HOST, ASan+UBSan | 22 kept, 0 dropped, 453 B |
| Combined firmware tree (1200 + 1300 + 1400), Audio Test 2 + diagnostics 2 | HOST build | links, section 53 present, stack gate PASS, 0 warnings ([MEMORY_REPORT.md](MEMORY_REPORT.md)) |
| On a radio | HARDWARE | NOT TESTED (hardware tests F1 to F4) |

To rerun the real-module check: put PR #17's `m17l_atest.c` and `m17l_atest.h` in a folder and run
`M17L_ATEST_SRC=<folder> tests/device_diagnostics/c/run.sh`.

## Static stack check

The `kv` callback is a function pointer inside PR #17's code. In the combined trial (Preview + Audio Test 2 +
diagnostics 2) `make stack-check` resolved it: its only unresolved pointer call is `hrc7000_audio_bits`, in RadioFoundry's
own modem driver and unrelated to these overlays. Every task fit, with no extra `tools/stack_check_edges.txt` line. If a later change makes the check report an
unresolved call there, add:

```
call m17l_atest_kv core/m17link/m17link_devdiag.c:m17l_diag_atest_kv
```

(the exact path of `m17l_atest_kv` follows where PR #17 places `m17l_atest.c` in the tree). See
[INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md).
