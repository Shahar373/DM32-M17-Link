<!-- SPDX-License-Identifier: MIT -->
# M17Link Field Preview 3.1: coordination package

Phase 0, 2026-12-24. Integration branch `integration/field-preview-3.1`, from `159827692c18191d291757773aa9d858cb6113c6`.
Installed firmware: source `5ea1b0d`, application `b880de69…`. **No production code, radio, Pi or service was changed.**
Contracts: **`fp31-contracts 1`**.

| Document | What |
|---|---|
| [PRODUCT_DECISIONS](PRODUCT_DECISIONS.md) | requirements, milestones, conflicts |
| [BASELINE_AUDIT](BASELINE_AUDIT.md) | branches, unmerged work, what exists, owner reports |
| [ARCHITECTURE](ARCHITECTURE.md) | components, desktop/web technology, ownership transitions |
| [SHARED_CONTRACTS](SHARED_CONTRACTS.md) · [examples](examples/) | versioned interfaces |
| [OWNERSHIP](OWNERSHIP.md) · [ownership.json](ownership.json) | who may edit what; crossing a boundary |
| [INTEGRATION_PLAN](INTEGRATION_PLAN.md) | starting the branches, merge order, gates |
| [TEST_MATRIX](TEST_MATRIX.md) | evidence categories, baseline results, regression |
| [RESOURCE_BUDGET](RESOURCE_BUDGET.md) | flash, RAM, stack, removable components, profiles |
| [UPDATE_ARCHITECTURE](UPDATE_ARCHITECTURE.md) | firmware distribution and update |
| [RF_LAB_ARCHITECTURE](RF_LAB_ARCHITECTURE.md) | measurements and the SDR provider |
| [ADAPTIVE_RESEARCH](ADAPTIVE_RESEARCH.md) | constraints and acceptance criteria |
| [HEBREW_UX](HEBREW_UX.md) | Hebrew-only and RTL criteria |
| [HARDWARE_ACCEPTANCE](HARDWARE_ACCEPTANCE.md) · [ST02_CURRENT_STATE](ST02_CURRENT_STATE.md) | plans for the radios; nothing run |
| [RISKS](RISKS.md) | risks and contradictions |

## Readiness for Sessions 1–6

"Ready" means the session can start on host work. None may flash, transmit, or touch a radio or the Pi.

| Session | Start | Limits until resolved |
|---|---|---|
| S1 updater | **ready, simulator only** | owner: confirm the dependency on the external write tool (X-6); publishing rule keeps GitHub Releases off (C-1); waits on S4's lease API for integration |
| S2 Studio/CPS | **ready for offline CPS and the desktop spike** | no radio codeplug write (ST-02, no protocol); web screens wait for S4's split |
| S3 firmware | **ready for audit, profiles and host tests** | no resource room in `full`; no candidate is approved; automatic role and PTT priority need design review |
| S4 gateway | **ready**; its enabling commit goes first | PTT priority on hardware unproven (C-4) |
| S5 research | **ready** | isolated |
| S6 maps/analytics | **ready for data models, maps, providers** | web screens wait for S4's split; radio counters only what exists |

**No blocker to launching all six together**, provided S4's enabling commit is treated as the first integration item.
Before launch the coordinator should: give the coordination SHA ([how to start](INTEGRATION_PLAN.md#starting-the-six-branches)),
check CI on it, and answer or explicitly postpone C-1, C-4 and X-6.
