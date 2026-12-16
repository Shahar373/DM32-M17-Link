# Phase 27A stability tests (SIMULATION, SYNTHETIC)

Generated from `data/stability_*.json`, `data/endurance_*.json` and `data/diag_campaign.json`. Each campaign is seeded; the same seed and simulator give the same scripts. Random key presses on the radio's own keys are not the operator's authorization: no campaign arms the host link or queues a host transmission (both asserted on every chunk).

| Run | Simulator | Seed | Actions | Chunks | Failed | Audio cycles | Operator sends (traced to OK on Send) | PTT presses / not transmitted | Auto-lock unlocked | Remote TX on at end | Sanitizers | Completed | Seconds |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| stability_en_seed2027 (count) | uiSimRC1_en_asan | 2027 | 100,000 | 200 | 0 | 786 | 0 | 129 / 3 | 1 | 1 | ASan+UBSan | yes | 323.5 |
| stability_he_seed27 (count) | uiSimRC1_he_asan | 27 | 60,000 | 120 | 0 | 471 | 4 | 78 / 5 | 1 | 0 | ASan+UBSan | yes | 230.9 |

**Totals:** 160,000 navigation actions, 1,257 Audio Test cycles (targets: ≥ 50,000 and ≥ 1,000).

## Diagnostic snapshots

- Host collector: 10,000 damaged SYNTHETIC answers (seed 27), 0 failures; grades {'WARN': 2077, 'FAIL': 1193, 'PASS': 5257, 'UNKNOWN': 1473}.
- Firmware module on the host: `tests/device_diagnostics/c/run.sh 20000`: 20,000 snapshot cycles plain and 20,000 under ASan + UBSan, 0 bad cycles, widest answer 872 B of the 1024 B reply limit (`data/devdiag_c.json`).

## What the campaigns check, and what they found

See `tools/phase27a/stability.py` for the exact checks. The first runs (before the checker was corrected) reported 12 chunk failures; each was replayed and traced, and none was a firmware defect:

- 7 `tx` mismatches: the radio refused TX on a PTT press because random keys had tuned the VFO outside the TX bands (e.g. 162.550 MHz). Correct behaviour; the check is now `tx ≤ PTT presses`.
- 4 `m17a_sends=1`: random keys opened a received message, chose Reply > Quick reply and pressed OK on Send: the operator's own path. Each send is now traced to its key and must be OK on a Send row.
- 1 stuck screen: random Settings changes had turned auto key lock on and a 60 s wait locked the keys (the feature). The unwind now unlocks (held *) when the keys are locked.

Completed and interrupted runs are listed separately (Completed column). An endurance run stops at its deadline by design and counts as completed when it ran its whole time.
