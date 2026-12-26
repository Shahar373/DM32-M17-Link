<!-- SPDX-License-Identifier: MIT -->
# FP3.1 product decisions

Revision 2, 2026-12-24 (adds the interim decisions of Phase 1). Source: the coordinator's Phase 0 brief and the product owner's architecture addendum. These are **requirements**,
not evidence: nothing here says a feature exists. Where a decision cannot be met as written, the conflict is listed in
[§ Conflicts and open questions](#conflicts-and-open-questions) and in [RISKS.md](RISKS.md). The decision text is not reworded to hide it.

## System

| ID | Decision |
|---|---|
| PD-01 | Two radios only. Radio A `SHAHAR-1` (handheld), radio B `SHAHARG1` (vehicle base, CH340 to a Raspberry Pi 5 named `oldsdr`). |
| PD-02 | The radios communicate without the Pi, the Internet or GPS. Everything else is additive. |
| PD-03 | Windows M17Link Studio and a full Web interface share domain models, validation and workflows. |
| PD-04 | Bidirectional intelligible speech is the priority. Text and a valid position are the fallback. |
| PD-05 | Protections stay: TX guard, TX inhibit, immediate cancel, watchdog, TOT, calibration, recovery, rollback. Permissions are simplified, not removed. |
| PD-06 | Range goal 10–20 km and beyond. **No range claim without field evidence.** |

## Studio and Web

| ID | Decision |
|---|---|
| PD-10 | A Mission Planner-inspired radio management application with a **normal** level and an **advanced engineering** level. |
| PD-11 | Architecture covers: overview, radio management, full CPS and channel editing, messaging and delivery status, voice, maps and navigation, directional link quality, RF laboratory, Pi Gateway management, firmware updates, backup and recovery, advanced settings. |
| PD-12 | Evaluate the existing stack before proposing a desktop framework or new dependencies. Result: [ARCHITECTURE.md](ARCHITECTURE.md#desktop-and-web-technology). |

## Firmware distribution and update

| ID | Decision |
|---|---|
| PD-20 | Update sources: local packages, GitHub Releases, experimental builds, a user-selected branch, previous verified versions. |
| PD-21 | Build on demand with exact commit pinning, artifact integrity, compatibility checks and reproducible-build evidence. |
| PD-22 | Public or private application artifacts are separate from device-specific and proprietary codec material. Proprietary codec material is never uploaded to GitHub. |
| PD-23 | Building, validating, authorizing and installing are four separate steps. |
| PD-24 | Routine update under 180 s where technically feasible. Physical user actions are documented. |

See [UPDATE_ARCHITECTURE.md](UPDATE_ARCHITECTURE.md).

## Dedicated firmware

| ID | Decision |
|---|---|
| PD-30 | A dedicated M17Link radio experience. Evaluate three build profiles: `m17link-dedicated`, `m17link-engineering`, `m17link-full` (names follow repository conventions). |
| PD-31 | The dedicated profile excludes unneeded components at compile time where feasible, after a dependency audit, keeping recovery, calibration, diagnostics, immediate TX stop, hardware protection and rollback. Flash, RAM, stack and timing are compared with numbers. |
| PD-32 | The daily menu has four entries: **קשר**, **הודעות**, **מיקום**, **הגדרות**. The home screen structure is kept where useful. |

## Gateway local PTT priority

| ID | Decision |
|---|---|
| PD-40 | Default for radio B: a local physical PTT has priority over Gateway-originated transmission. |
| PD-41 | After release, Gateway operation resumes only after the current host session and TX state are validated. Stale, interrupted or uncertain transmissions are **never** resumed automatically. |
| PD-42 | Advanced settings allow other priority policies, including a dedicated modem configuration. |
| PD-43 | The CH340 cable and the shared data/PTT line are investigated before feasibility is asserted. A cable connection alone does not establish the Gateway role. |

## Adaptive link research

| ID | Decision |
|---|---|
| PD-50 | Evaluate A (symmetric), B (independent per direction), C (hybrid). B is preferred **only if** reliable receiver mode recognition is shown. |
| PD-51 | Each transmitter uses fresh information about the quality of **its own outgoing** direction. Local RSSI alone never implies outgoing quality. |
| PD-52 | Evaluate HD, Standard, Long Range, Robust Data against fixed-mode baselines under identical, seeded scenarios. |

## Loss of voice

| ID | Decision |
|---|---|
| PD-60 | Automatic fallback to text and valid location. |
| PD-61 | No automatic recorded-voice store-and-forward in this fallback. Separately requested Telegram voice features stay. |
| PD-62 | Show actual data availability and message outcomes. Loss of voice does not prove data works. Total link loss is shown differently from working robust data. |

## RF laboratory

| ID | Decision |
|---|---|
| PD-70 | Staged levels 1–4 (link quality and delivery; error and timing measurements; recorded experiments and reports; optional independent SDR receiver, initially SDRplay RSP1B, passive). |
| PD-71 | A provider interface for external receivers; normal operation needs no SDR. |
| PD-72 | Every metric is marked measured, estimated, derived or unavailable. Nothing the hardware cannot provide is invented. |

See [RF_LAB_ARCHITECTURE.md](RF_LAB_ARCHITECTURE.md).

## Language

| ID | Decision |
|---|---|
| PD-80 | User-facing language is Hebrew only: radio menus, Studio, Web, setup and update flows, errors, Telegram messages to the user, diagnostic explanations, recovery instructions. |
| PD-81 | RTL layouts with correct mixed direction. Acronyms, callsigns, protocol fields, identifiers, filenames, numbers and units stay as they are. Code, developer documents and protocol specifications may stay English. |
| PD-82 | Evaluate removing unused language resources from dedicated builds when safe. Add acceptance criteria for rendering, truncation, fonts, bidi and small screens. |

See [HEBREW_UX.md](HEBREW_UX.md).

## Milestones

| Milestone | Scope |
|---|---|
| **FP3.1** | Management, updater, CPS, dedicated interface, Gateway operations, RF measurement infrastructure, isolated adaptive research |
| **FP3.2** | Experimental on-radio adaptive integration, **only after** feasibility and resource gates |
| **FP3.3** | Advanced field operation, Pi Store & Forward, offline maps complete, range experiments |
| Later stable releases | Endurance, recovery, reliability, deployment |

A research objective of a later milestone is not an FP3.1 production requirement.

## Interim architecture decisions

Given by the coordinator with Phase 1, 2026-12-24. They hold until replaced; they do not close the question behind them.

| ID | Decision | Consequence |
|---|---|---|
| ID-1 | Firmware publication through GitHub Releases stays **disabled pending distribution review**. | The provider may exist as an interface; it cannot be switched on by a setting. No session uploads an image, also not as a workflow artifact. Answers C-1 for now. |
| ID-2 | S1 **may integrate the existing external flashing utility through a verified adapter**. | Conditions in [UPDATE_ARCHITECTURE](UPDATE_ARCHITECTURE.md#adapter-for-the-external-write-tool). It permits writing and simulating the code. It is **not** an approval to flash. Answers X-6. |
| ID-3 | Local PTT has priority **wherever it can be physically detected**. Immediate interruption **during active host transmission stays hardware-dependent**. | Contract C6 already says this and does not change. UIs promise priority only for the states where the radio sees its PTT; during host transmission they say that it may take effect late. Answers C-4 for the design; the hardware gates HW-G* stay open. |
| ID-5 | **S3-3, 2026-12-25:** the radio **may send its own standard M17 receipt** after the operator's PTT took the priority from the computer. | Only under the seven conditions of contract [C12](SHARED_CONTRACTS.md#c12-delivery-status), revision 5. One owner of the receipts at a time. |
| ID-6 | **S3-6, 2026-12-25:** Standalone is **temporary**: Automatic again after a restart. | Contract C5, revision 5. The radio says "עצמאי עד להפעלה מחדש" or "עצמאי זמני". No settings write is added for it; a restart permits nothing and sends nothing old. |
| ID-4 | **Deliberate physical interruption during firmware writing is deferred.** | Simulated only. S1's step U-8 is not run. A hardware approval, when there is one, does not include it. |

## Conflicts and open questions

These are reported, not resolved. The owner or coordinator decides.

C-1 and C-4 have interim decisions (ID-1, ID-3) above.

| # | Conflict | Proposed handling until decided |
|---|---|---|
| C-1 | PD-20 (GitHub Releases) conflicts with [AGENTS.md](../../AGENTS.md): "Never publish firmware binaries or create a public release". Firmware images also link c2fx (licence question open) and use IMBE (legal position not established, accepted by the owner for **private** use). | The updater implements the **source** abstraction. The GitHub Releases provider stays disabled until the owner changes the rule and the licensing is answered. A private release in the owner's own repository is still a distribution decision for the owner. |
| C-2 | PD-20/PD-21 (build on demand, any branch) versus the per-image approval practice: every installed image so far had an approved SHA-256. | Building and validating are automatic; **authorizing** stays an explicit per-SHA-256 owner step (UPDATE_ARCHITECTURE § States). |
| C-3 | PD-24 (< 180 s): the installed path reads and backs up 16 MiB data flash on first install. No timing of any step on real hardware is recorded in the repository. | Define "routine update" as program-flash only with a recent verified backup. Measure before promising a number. |
| C-4 | PD-40 (local PTT priority): the data line is the PTT line, and the FP3 review records that a computer-originated transmission does not stop at once on PTT (0.9 to 1.1 s in simulation, [PTT_TIMING](PTT_TIMING.md)). | Feasibility is **unproven** on this cable; hardware gates HW-G* in [HARDWARE_ACCEPTANCE.md](HARDWARE_ACCEPTANCE.md). |
| C-5 | PD-80 (Hebrew only) versus the existing English-first applications and English log/error strings. | Error **codes** stay English and stable; Hebrew text is chosen by the UI from the code. No string is removed from engineering logs. |
| C-6 | PD-30 asks for `m17link-full`; the installed image is `m17link-fp3-full` and already leaves 1,800 B under the flash gate and 2,457 B under the RAM gate. | `m17link-fp3-full` **is** the `full` profile and the rollback target. New features go to the dedicated profile after removals free space. |
| C-7 | The owner reports that radios exchanged IMBE voice and messages. The repository records approval for **installation** and ST-02 on radio B without transmission, and **no** transmission stage. | Recorded as a new owner report without judging it. Whether the dummy-load order was followed is not recorded. Independent sessions never treat this as authorization to transmit. |
| C-8 | ST-02 forbids settings or CPS writes until it passes; the radios are reported in use. | [ST02_CURRENT_STATE.md](ST02_CURRENT_STATE.md): the precondition can no longer be claimed; the measurement is still worth doing. |
