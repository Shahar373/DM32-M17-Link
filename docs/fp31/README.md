<!-- SPDX-License-Identifier: MIT -->
# M17Link Field Preview 3.1: coordination package

Phases 0 to 3, 2026-12-25. Integration branch `integration/field-preview-3.1`, from `159827692c18191d291757773aa9d858cb6113c6`.
Installed firmware: source `5ea1b0d`, application `b880de69…`. **No radio, Pi or installed service was changed.**
Contracts: **`fp31-contracts 6`**. The current integrated host candidate: [CANDIDATE_4](CANDIDATE_4.md). State of every session: [COORDINATION](COORDINATION.md).

| Document | What |
|---|---|
| **[CANDIDATE_4](CANDIDATE_4.md)** | the current integrated host candidate, `83e6afc9`, accepted by Session 8: candidate 3 with S8-74 to 78 and S8-80 |
| **[CANDIDATE_4_READINESS](CANDIDATE_4_READINESS.md)** | **one page for the owner:** what is proven, the nine verdicts, the gates before the first installation, the decisions |
| **[windows-prep](windows-prep/README.md)** | the owner's package for Windows: demonstrations, checks, recovery file, Hebrew guides; state of the recovery image |
| **[GATES_REASSESSMENT](GATES_REASSESSMENT.md)** | every hardware gate against the owner's real equipment, and the least that is needed |
| **[RADIO_A_PLAN](RADIO_A_PLAN.md)** | radio A: order, ST-02, which image first. Approves nothing |
| [bench-drafts](bench-drafts/README.md) | drafts of the cable's check and of a reading ST-02, not approved |
| [CANDIDATE_3](CANDIDATE_3.md) | the third one, kept as it was: corrections of candidate 2, the state of the findings, builds, tests, limits |
| [CANDIDATE_2](CANDIDATE_2.md) | the second one, kept as it was: contents, features, changes since the first |
| [CANDIDATE_3_DELTA](CANDIDATE_3_DELTA.md) | what was allowed into candidate 3, how Session 8's findings are handled, and the checklist |
| [D1_DIRECTION](D1_DIRECTION.md) | attached without permission to transmit: approved direction, open questions, **not implemented** |
| [CPS_WRITE_STATUS](CPS_WRITE_STATUS.md) | writing the codeplug is disabled; its limits classified |
| [evidence](evidence/README.md) | the original files of the endurance runs of candidates 2 to 4 |
| [CANDIDATE](CANDIDATE.md) | the first one, kept as it was, and what hardware must still show |
| **[REVIEW_PACKAGE](REVIEW_PACKAGE.md)** | evidence package for the independent review (Session 8) |
| **[s8/INDEPENDENT_REVIEW](s8/INDEPENDENT_REVIEW.md)** | what Session 8 found in candidate 2: nine verdicts, 47 findings. Unedited |
| [PTT_TIMING](PTT_TIMING.md) | local PTT while a computer transmits, in time |
| [PRODUCT_DECISIONS](PRODUCT_DECISIONS.md) | requirements, milestones, conflicts |
| [BASELINE_AUDIT](BASELINE_AUDIT.md) | branches, unmerged work, what exists, owner reports |
| [ARCHITECTURE](ARCHITECTURE.md) | components, desktop/web technology, ownership transitions |
| [SHARED_CONTRACTS](SHARED_CONTRACTS.md) · [examples](examples/) | versioned interfaces |
| [OWNERSHIP](OWNERSHIP.md) · [ownership.json](ownership.json) | who may edit what; crossing a boundary |
| [INTEGRATION_PLAN](INTEGRATION_PLAN.md) | starting the branches, merge order, gates |
| [ENABLING_REVIEW](ENABLING_REVIEW.md) | review and merge of the S4, S3 and S2 enabling commits; log |
| [COORDINATION](COORDINATION.md) | S1 to S6: commits, CI, findings, decisions |
| [OWNERSHIP_REVIEW](OWNERSHIP_REVIEW.md) | the serial port: every program that opens it |
| [VALIDATION](VALIDATION.md) | endurance and reproducible builds |
| [CI_COVERAGE](CI_COVERAGE.md) | what CI runs, silent skips, gaps, the intermittent failure |
| [TEST_MATRIX](TEST_MATRIX.md) | evidence categories, baseline results, regression |
| [RESOURCE_BUDGET](RESOURCE_BUDGET.md) | flash, RAM, stack, removable components, profiles |
| [UPDATE_ARCHITECTURE](UPDATE_ARCHITECTURE.md) | firmware distribution and update |
| [CPS_ARCHITECTURE](CPS_ARCHITECTURE.md) | radio configuration: reading, round trip, authorization on the radio, reserved identifiers, staged-write study |
| [UPDATER_REVIEW](UPDATER_REVIEW.md) | findings for S1 and S4, all settled |
| [RF_LAB_ARCHITECTURE](RF_LAB_ARCHITECTURE.md) | measurements and the SDR provider |
| [ADAPTIVE_RESEARCH](ADAPTIVE_RESEARCH.md) | constraints and acceptance criteria |
| [lrd](lrd/README.md) | Long Range Data: readiness for a later version. **Not in FP3.1** |
| **[HARDWARE_ORDER](HARDWARE_ORDER.md)** | which hardware step comes when: cable, backup, ST-02, FP3.1, laboratory. Approves nothing |
| [HEBREW_UX](HEBREW_UX.md) | Hebrew-only and RTL criteria |
| [HARDWARE_ACCEPTANCE](HARDWARE_ACCEPTANCE.md) · [ST02_CURRENT_STATE](ST02_CURRENT_STATE.md) | plans for the radios; nothing run |
| [RISKS](RISKS.md) | risks and contradictions |

## Readiness for Sessions 1–6

"Ready" means the session can start on host work. None may flash, transmit, or touch a radio or the Pi.

| Session | Start | Limits until resolved |
|---|---|---|
| S1 updater | **ready, simulator only** | external write tool through a verified adapter (ID-2); GitHub Releases stay off (ID-1); merged after [the S1/S4 test](UPDATER_REVIEW.md) |
| S2 Studio/CPS | **ready for offline CPS and the desktop spike** | no radio codeplug write (ST-02, no protocol); web screens wait for S4's split |
| S3 firmware | **ready for audit, profiles and host tests** | no resource room in `full`; no candidate is approved; automatic role and PTT priority need design review |
| S4 gateway | **ready**; its enabling commit goes first | PTT priority only where detectable; during host TX hardware-dependent (ID-3) |
| S5 research | **ready** | isolated |
| S6 maps/analytics | **ready for data models, maps, providers** | web screens wait for S4's split; radio counters only what exists |

The six sessions started from `d3c3c17`. C-1, C-4 and X-6 have [interim decisions](PRODUCT_DECISIONS.md#interim-architecture-decisions).
