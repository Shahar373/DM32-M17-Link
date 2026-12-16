<!-- SPDX-License-Identifier: MIT -->
# Phase 25B: performance

Evidence: **SIMULATION** on the host (uiSimPreview) and **BUILD** (static stack analysis). Timing on the radio is
**NOT VERIFIED**: host times say nothing about the radio's CPU and are given only to show the campaign is reproducible
and bounded.

## Navigation stress campaign

`tools/phase25b/stress_nav.py`: seeded random key presses (never PTT, never a key that transmits) mixed with 6 %
synthetic events (received texts and reports, received voice, voice + data and data calls with random signal levels,
waits up to 700 s). 20 chunks of 500 actions, each chunk a fresh simulator process that ends with Back ×4, a held
Back, and a check that the screen stack is empty. Built with AddressSanitizer and UndefinedBehaviorSanitizer; any
report fails the chunk.

| Run | Actions | Failures | Sanitizer reports | Host time | Max RSS (host) | Sends |
|---|---:|---:|---:|---:|---:|---:|
| English, seed 25 | 10,000 | 0 | 0 | 30.3 s | 26.2 MiB | 1 |
| English, seed 2026 | 10,000 | 0 | 0 | 32.8 s | 26.3 MiB | 0 |
| Hebrew, seed 25 | 10,000 | 0 | 0 | 33.5 s | 26.1 MiB | 1 |
| Hebrew, seed 2026 | 10,000 | 0 | 0 | 34.2 s | 26.1 MiB | 0 |
| **Total** | **40,000** | **0** | **0** | | | |

The one send in each seed-25 run was traced to its key press: the walk had highlighted **Send** on the Write screen
and pressed OK (chunk 17, action 354). That is the only way to send. Nothing was sent any other way.

Before the final runs, the campaign found three defects ([KNOWN_ISSUES.md](KNOWN_ISSUES.md)): two in the simulator
(KI-25B-1, KI-25B-2) and undefined behavior in `m17l_vd.c` (KI-25B-3). All three are fixed.

Reproduce: build the sanitized simulator, then run the tool with the same seed:

```bash
make -C firmware/_work/pr/tests/host -B SANITIZE=1 uiSimPreview
```

```bash
python tools/phase25b/stress_nav.py --sim firmware/_work/pr/tests/host/uiSimPreview --actions 10000 --seed 25 --sanitizers address,undefined --out /tmp/stress.json
```

## Redraw and flicker

For each of three home states (quiet, last heard, receiving), three pairs of frames 50 ms apart were drawn with
nothing changing. At most one pair can cross a second boundary (an age moving from "0s ago" to "1s ago" is a real
change). In every run at least two pairs were identical in every state: the home does not repaint without a change.

## Start-up

The boot screen adds no wait, buffers nothing and draws text, one rule and, for B, three arcs. Its time on the radio is
NOT VERIFIED; the hardware plan measures it.

## Stack

The static worst case of every task is unchanged from Lean ([MEMORY_REPORT.md](MEMORY_REPORT.md)). The UI task keeps
640 B free; the gate needs 384 B.
