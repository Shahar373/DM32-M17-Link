<!-- SPDX-License-Identifier: MIT -->
# Phase 22B.3: memory and stack analysis

Evidence labels: **ARITHMETIC** (exact), **CSKY-BUILD** (cross-compiled with csky-elf-gcc 14.2.0, `-mcpu=ck803s
-mdsp`, never run), **MEASURED earlier** (free RAM figures quoted from earlier phases, sources given). Data:
[results/memory.json](../../research/audio-lab/phase22b/results/memory.json),
[results/csky_adiag.txt](../../research/audio-lab/phase22b/results/csky_adiag.txt).

## 1. Bytes per recording length (ARITHMETIC; 8 kHz, 16-bit)

| s | PCM16 | A-law | 3200 | 1600 | COMPARE pool (A-law + 3200 + 1600 + 16) | + context 408 B | + own codec state 7,380 B |
|---|---|---|---|---|---|---|---|
| 1 | 16,000 | 8,000 | 400 | 200 | 8,616 | 9,024 | 16,404 |
| 2 | 32,000 | 16,000 | 800 | 400 | 17,216 | 17,624 | 25,004 |
| 3 | 48,000 | 24,000 | 1,200 | 600 | 25,816 | 26,224 | 33,604 |
| 5 | 80,000 | 40,000 | 2,000 | 1,000 | 43,016 | 43,424 | 50,804 |
| 10 | 160,000 | 80,000 | 4,000 | 2,000 | 86,016 | 86,424 | 93,804 |
| 15 | 240,000 | 120,000 | 6,000 | 3,000 | 129,016 | 129,424 | 136,804 |
| 30 | 480,000 | 240,000 | 12,000 | 6,000 | 258,016 | 258,424 | 265,804 |

Overheads included: the 408-byte context (`sizeof(m17l_adiag_t)` on CK803S, CSKY-BUILD), the pool header (16 B for
COMPARE, 8 B for a direct codec take), rounding to whole 40 ms frames, and the codec flush frames. "Own codec state"
is what the diagnostic would need if it could **not** borrow the voice path's codec memory (1,476 + 512 + 5,392 B,
the figures used in `run_22b.py`); the design borrows it, because the voice path is idle while the menu is open
(measured `static_codec` .bss 7,896 B, `docs/memory/BASELINE.md`).

Direct takes per 10 s: **3200: 4,008 B; 1600: 2,008 B**; the cap is 10 s whatever the pool (`M17L_ADIAG_MAX_MS`;
the code refuses to compile above 20 s).

## 2. What fits (rule: a diagnostic may use at most 25 % of a profile's free static RAM)

| Profile | Free static RAM (source) | 25 % | Pool after context | Compare | Original | 3200 | 1600 |
|---|---|---|---|---|---|---|---|
| m17link-daily | 29,840 (firmware/profiles.md) | 7,460 | 7,052 | — | — | 10 s | 10 s |
| m17link-integration | 27,256 (RAM_ANALYSIS §1) | 6,814 | 6,406 | — | — | 10 s | 10 s |
| m17link-lean | 47,152 (RAM_ANALYSIS §1) | 11,788 | 11,380 | 1.32 s | 1.40 s | 10 s | 10 s |
| m17link-lean-net | 37,608 (RAM_ANALYSIS §1) | 9,402 | 8,994 | 1.04 s | 1.12 s | 10 s | 10 s |

"—" = under 1 s, reported on screen as *memory unavailable* (the engine refuses rather than offering a uselessly
short take).

Capacity per pool (the engine's own `capacity_ms`, tested equal in C and Python):

| Pool | Compare | Original | 3200 | 1600 |
|---|---|---|---|---|
| 4,096 B | — | — | 10 s | 10 s |
| **6,144 B (radio design)** | — | — (0.96 s) | **10 s** | **10 s** |
| 8,192 B | — | 1.00 s | 10 s | 10 s |
| 12,288 B | 1.40 s | 1.52 s | 10 s | 10 s |
| 16,384 B (lean evaluation) | 1.88 s | 2.04 s | 10 s | 10 s |
| 26,624 B | 3.08 s | 3.32 s | 10 s | 10 s |

**Feasible durations (recommendation):** a 6,144-byte pool (6,552 B with the context, 22 % of daily free RAM)
gives 10 s of 3200 and 10 s of 1600. "Original playback" needs ≥ 8,192 B for 1 s; offer it only in a build that
can spare 8.6 kB (lean: 1.4 s), and show *memory unavailable* elsewhere. A 30 s take of anything but the codecs is
not feasible on this radio (240 kB A-law).

## 3. Bounded, owned buffers

- One pool, lent at `init(a, pool, len, codec)`; capacity is computed once from `len` and never exceeded
  (`test_full_pool_stops_recording`). No heap anywhere in the module (undefined-symbol test).
- The context (408 B) holds a 160-sample work buffer so `process_step` does not put 320 B on the stack.
- `exit` wipes the pool and the context; `cancel` wipes the take (`test_cancel_in_every_state_and_wipe`).
- 40 repeated record/process/play cycles: Python heap growth < 64 KiB (tracemalloc); 300 takes through the C module:
  RSS growth < 4 MiB (`test_native_no_rss_growth`). HOST.

## 4. Code size and stack (CSKY-BUILD)

| | −Os | −O2 |
|---|---|---|
| Module text / data / bss | **2,864 / 0 / 0 B** | 3,616 / 0 / 0 B |
| Switch off (`M17L_AUDIO_DIAG=0`) | 0 / 0 / 0 | 0 / 0 / 0 |
| Worst static stack, `mic_block` (live 1600 encode) | 592 B | 1,088 B |
| `process_step` | 580 B | 1,072 B |
| `play_block` (3200 decode) | 716 B | 816 B |
| Module's own largest frame | 60 B (`mic_block`) | 52 B over the codec chain |
| Other entry points | ≤ 44 B | ≤ 76 B |

The codec call chains dominate (c2x1600 encode 1,036 B at −O2, c2fx decode 800 B). These are the **same chains the
voice path already runs** in the audio task when transmitting and receiving. The diagnostic replaces the voice call
in the audio task (it never nests inside it), so its extra stack is its own frame: **≤ 60 B**. The audio task's
measured static margin is 1,620 B of 6,144 B (docs/memory/STACK_REPORT.md); the expected margin with the diagnostic
is ≈ 1,560 B. UI-task calls (`record_start`, `status`, `cancel`) need ≤ 44 B; the UI task has 428 B free: fits, but
it is the tightest task, so the integrator must not put the status struct (56 B) on the UI stack inside a deep call
(IR-22B-1). All of this is static analysis; **a stack watermark on the radio is required** (HARDWARE_VALIDATION_PLAN
H-22B-3).

## 5. CPU (HOST, indicative only)

The 3200/1600 tests do per 20 ms exactly one encoder call (recording) or one decoder call (playing): the same load as
a call. COMPARE does both encodes after recording (2 × (blocks + 2) steps). On the radio the time per step is unknown
(no C-SKY run); the integrator should run `process_step` at most once per audio block.
