<!-- SPDX-License-Identifier: MIT -->
# Resource and feasibility audit

2026-12-24. **Nothing was rebuilt for this audit.** Figures are read from committed records; the percentages were recomputed.
No linker script, map or binary is in the repository, so region sizes rest on the repository's documents and tools.

## The installed candidate

`m17link-fp3-full`, source `5ea1b0d`, application SHA-256 `b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be`
([record](../field-preview-3/README.md), [pins](../../tools/fp3-kit/candidate.json); the independent review reports the same hash).

| | Used | Region | Share | Physical | Under the 85 % line |
|---|---|---|---|---|---|
| Flash (application) | 764,152 B | 901,120 B (`0x0300C000`–codec slot `0x030E8000`) | 84.80 % | 1 MiB | **1,800 B** (line 765,952) |
| Static RAM incl. RTOS heap | 177,280 B | 211,456 B | 83.84 % | 288 KiB, of which 83,456 B is the codec window | **2,457 B** (line 179,737) |
| Modem SRAM (outside main RAM) | 11,200 B | 12,128 B | 92 % | | lab image figure; see `docs/fp3/data` |

Stale figures elsewhere: `docs/fp3/FULL.md` says 764,148 B and SHA `220911…` (commit `0ba6560`, superseded).

## Which limits are enforced

| Limit | Enforced by |
|---|---|
| Image ≤ 901,120 B | `tools/preflight/m17link_preflight.py` |
| Flash and RAM ≤ 85 % | **policy without a gate**; growth over it is a warning in the regression report |
| Every task's static worst case fits, with 128 B margin | RadioFoundry `make stack-check`, CI |
| Per-task free-stack floors (tolerance 32 B) | `firmware/stack_floors.json`, `tools/fwmatrix/stack_gate.py`, `ci.yml`, `tools/fp3/clean_build.sh` |
| UI task free ≥ 384 B | CI |

## Stack (static estimates, bytes free)

| Task | start | host | input | radio | ui | audio | dmr | dmrrf | gps |
|---|---|---|---|---|---|---|---|---|---|
| RC1 | 672 | 1,252 | 396 | 712 | 636 | 1,620 | 696 | 436 | 988 |
| floor | 664 | 1,220 | 364 | 704 | 608 | 1,588 | 676 | 404 | 956 |

The least room above a floor: **radio 8 B, start 8 B**, dmr 20 B, ui 28 B; the others 32 B.

## Regression report

`tools/fp31/resource_report.py` compares every CI build with [`resource_baseline.json`](../../tools/fp31/resource_baseline.json) (CI build of `d3c3c17`: 14 profiles; FP3 full has
exactly the figures above). It is in the summary of the `firmware` job and in the artifact `firmware-evidence`.

- It **reports**. Growth over the 85 % line and lost stack are warnings; the gates in the table above still decide.
- All of it is a **static estimate**. Runtime evidence has its own table, needs a category, source and image hash, and is empty in CI: **no runtime
  stack, heap or timing value has been recorded in this form yet**.
- Missing evidence is an error. A new baseline is a commit of its own, with the reason.

## Static versus measured

| Item | Status |
|---|---|
| Flash, RAM, stack | **static** (build and analysis); static stack analysis cannot see every indirect call or real nesting |
| Boot, start-up stacks above floors, heap free 6,776 B, no crash record (radio B) | **owner-reported** reading, 2026-12-23; `RESOURCE_STUDY.md` also mentions an older reading of the same number |
| Codec and Viterbi time | **never measured** on a DM32. Estimate 19.4–24.6 ms per 20 ms HD step, buffered by 64 ms (K8) |
| Run-time stack high-water under load, audio under-runs | not measured |
| Modem SRAM ownership with codec 049 | not measured (ST-02) |

## Optional components (candidates only; nothing removed in Phase 0)

Single-switch measurements against **FP2.1**, not FP3 full; they **do not add up** and some memory is shared.
[RESOURCE_STUDY.md](../fp3/RESOURCE_STUDY.md) is the source.

| Component | Flash B | RAM B | For dedicated | Check first |
|---|---|---|---|---|
| Extra-large and big fonts | 22,664 (big only 7,224) | 0 | candidate | Hebrew readability (HE-3) |
| Audio Test | 16,916 | 9,152 | move to engineering | HD DATA uses its 8 KiB pool: the RAM may not come back |
| Device diagnostics | 10,312 | 1,424 | **keep a minimum** (PD-31) | which parts recovery needs |
| GPS satellite view | 6,452 | 168 | candidate | |
| Signalling tones | 6,292 | 760 | candidate | the owner's use of FM |
| Fast CPS | 4,200 | 224 | **keep** | the CPS plan needs it |
| Broadcast FM | 3,756 | 48 | candidate | |
| DMR emergency | 3,496 | 168 | **keep** (safety) | |
| RadioFoundry diagnostics page | 3,292 | 0 | candidate | |
| Crash report | 2,108 | 312 | **keep** while hardware is unproven | |
| Airband | 1,276 | 16 | candidate | |
| Debug memory commands | 1,152 | 0 | engineering | ST-02 needs them |
| DTMF, start-up melody | 1,444 | 8 | candidate | |
| English catalog | **not measured** | 0 | evaluate | HE section |
| DMR as a whole | **not measured** | | evaluate with care | M17 and HD borrow its RAM |

Already off in FP3 full: APRS, P25, NXDN, hotspot, satellite TLE, SFR, trunking, advanced DMR services, DMR IP gateway and
on-radio IP, band scope. Codec 2 1600, CSMA and DMR cannot be switched off alone. The `m17link-lean` profiles exist
([profiles.md](../../firmware/profiles.md)) and are the starting point for the dependency audit.

## Three profiles (to be built by S3)

| Product name | Basis | Contents |
|---|---|---|
| `m17link-full` = existing `m17link-fp3-full` | as installed | no new features. Candidates 1 to 3: the installed program. From candidate 4 on with the correction of S8-74; the rollback target is the installed image itself, `5ea1b0d` |
| `m17link-dedicated` | new, from fp3-full minus the audited candidates | daily use |
| `m17link-engineering` | dedicated plus diagnostics | bench use; may have to drop something else: there is no free room to add to `full` |

Keep in every profile: TX guard and inhibit, immediate stop, TOT, watchdog, crash record, calibration handling, read-only debug
view, the storage repairs (ST-01/02), and a path back.

**Required comparison per profile** (static): flash, RAM, modem SRAM, per-task stack, image hash from two builds. **Timing**
(measured on hardware, later): HD encode/decode per step, Viterbi, UI frame time, boot time.

**Proposed FP3.2 entry gate** (owner to confirm): dedicated has ≥ 32 KiB flash and ≥ 8 KiB RAM free under the 85 % lines,
UI stack ≥ 128 B above its floor, ST-02 passed, and HD step time measured with margin. The numbers are a proposal, not a
derived requirement.

## Candidate 3, 2026-12-27

Only S8-01 changed firmware: `m17link-dedicated` 689,036 bytes (+96) and 170,736 RAM (the same), `m17link-engineering` 714,072 (+96) and 172,232 (+8). Free stack is the same in every task that is compared.
`m17link-fp3-full` and `m17link-fp3-base` are the same programs. Hashes: [CANDIDATE_3](CANDIDATE_3.md#firmware).

## Candidate 4, 2026-12-28

Only S8-74 changed firmware, by one switch in `m17link-fp3-full` and what derives from it: +88 bytes of flash each. RAM: `fp3-full` the same, `dedicated` and `engineering` +8. Free stack is the same in every task.
Room left in `m17link-fp3-full`: **1,712 bytes of flash** under the 85 % line (765,952) and 2,457 bytes of RAM. Hashes: [CANDIDATE_4](CANDIDATE_4.md#firmware).
