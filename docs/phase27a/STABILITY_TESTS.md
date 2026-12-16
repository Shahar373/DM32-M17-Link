# Phase 27A stability tests (SIMULATION, SYNTHETIC)

Generated from `data/stability_*.json`, `data/endurance_*.json` and `data/diag_campaign.json`. Each campaign is seeded; the same seed and simulator give the same scripts. Random key presses on the radio's own keys are not the operator's authorization: no campaign arms the host link or queues a host transmission (both asserted on every chunk).

| Run | Simulator | Seed | Actions | Chunks | Failed | Audio cycles | Operator sends (traced to OK on Send) | PTT presses / not transmitted | Auto-lock unlocked | Remote TX on at end | Sanitizers | Completed | Seconds |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| stability_en_seed2027 (count) | uiSimRC1_en_asan | 2027 | 100,000 | 200 | 0 | 786 | 0 | 129 / 3 | 1 | 1 | ASan+UBSan | yes | 323.5 |
| stability_he_seed27 (count) | uiSimRC1_he_asan | 27 | 60,000 | 120 | 0 | 471 | 4 | 78 / 5 | 1 | 0 | ASan+UBSan | yes | 230.9 |
| endurance_60min_seed60_run1 (endurance) | uiSimRC1_en_asan | 60 | 1,166,000 | 2332 | 1 | 9275 | 26 | 1365 / 26 | 19 | 8 | ASan+UBSan | yes (deadline) | 3601.0 |
| endurance_60min_seed60_run2 (endurance) | uiSimRC1_en plain (file named uiSimRC1_en_asan_fix) | 60 | 2,363,000 | 4726 | 0 | 18819 | 44 | 2840 / 70 | 41 | 19 | none (plain build) | yes (deadline) | 3600.1 |
| endurance_60min_seed60_run3 (endurance) | uiSimRC1_en_asan_fix2 | 60 | 1,212,000 | 2424 | 0 | 9624 | 27 | 1429 / 30 | 19 | 8 | ASan+UBSan | yes (deadline) | 3600.6 |

**Totals:** 4,901,000 navigation actions, 38,975 Audio Test cycles (targets: ≥ 50,000 and ≥ 1,000).

## Diagnostic snapshots

- Host collector: 10,000 damaged SYNTHETIC answers (seed 27), 0 failures; grades {'WARN': 2077, 'FAIL': 1193, 'PASS': 5257, 'UNKNOWN': 1473}.
- Firmware module on the host: `tests/device_diagnostics/c/run.sh 20000`: 20,000 snapshot cycles plain and 20,000 under ASan + UBSan, 0 bad cycles, widest answer 872 B of the 1024 B reply limit (`data/devdiag_c.json`).

## What the campaigns check, and what they found

See `tools/phase27a/stability.py` for the exact checks. The first runs (before the checker was corrected) reported 12 chunk failures; each was replayed and traced, and none was a firmware defect:

- 7 `tx` mismatches: the radio refused TX on a PTT press because random keys had tuned the VFO outside the TX bands (e.g. 162.550 MHz). Correct behaviour; the check is now `tx ≤ PTT presses`.
- 4 `m17a_sends=1`: random keys opened a received message, chose Reply > Quick reply and pressed OK on Send: the operator's own path. Each send is now traced to its key and must be OK on a Send row.
- 1 stuck screen: random Settings changes had turned auto key lock on and a 60 s wait locked the keys (the feature). The unwind now unlocks (held *) when the keys are locked.

## The endurance run's ASan report (run 1, seed 60, chunk 696)

The first 60-minute run completed with 1 failed chunk of 2,332: an AddressSanitizer SEGV drawing a toast. Replayed, reduced to 19 keys (Zones, a find term, Create New Zone three times, a name, OK) and traced with a watchpoint: the simulator's zone-edit stub (`tests/host/sim/ui_sim.c`, as in the pinned RadioFoundry tree) wrote a text into `ui_event_t`'s union where the UI reads the `why` key, so the toast pointed into the text's bytes. The radio's own path (`ui_svc_storage.c`, `save_failed(zone_edit_text(r))`) posts a key: **a simulator defect, not a firmware defect** (SOURCE REVIEW + SIMULATION). Fixed in overlay 1500 (host simulator only; no firmware source changed), kept as a regression case (`tests/preview/test_rc1_sim.py::zone_refused_toast`, which fails on the old simulator), and the run was repeated with the same seed. Run 1 and its failing script stay in `data/` as recorded.

Run 2 (seed 60, after the fix) ran its hour with 0 failures, but on a plain simulator build: a later test-suite rebuild without `SANITIZE=1` had replaced the ASan build before it was copied (checked with `nm`: no `__asan_init`), so it counts as a plain run and its record says so. Run 3 repeats the hour under ASan + UBSan with the same seed: 1,212,000 actions, 0 failed chunks, 9,624 Audio Test cycles.

Completed and interrupted runs are listed separately (Completed column). An endurance run stops at its deadline by design and counts as completed when it ran its whole time.
