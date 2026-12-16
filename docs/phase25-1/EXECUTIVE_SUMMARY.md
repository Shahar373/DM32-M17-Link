# Phase 25.1: executive summary

**Phase 25.1 integrated four parallel phases into `develop` and evaluated them together. Everything was checked on
a host, in a simulator, or by building images. Nothing ran on a radio. No default changed and nothing was
released.**

Evidence labels: SOURCE REVIEW, HOST, SIMULATION, SYNTHETIC, BUILD, CI. Every hardware item is HARDWARE NOT VERIFIED.

## Outcome

| Question | Answer | Evidence |
|---|---|---|
| Were the four PRs merged? | Yes, in the order 18B (#14), 19B (#13), 22B (#12), 25A (#11). Each used a merge commit, and each was merged only after CI passed on its exact head. CI on develop was green after each merge. | [MERGE_LOG.md](MERGE_LOG.md) |
| Did they conflict? | Git found no conflict, and the overlays applied with no fuzz. One real conflict existed: the 19B storage adapter and the 18B contract disagreed on conversation ids and flags. It is resolved by one shared contract, **m17a@1.1**. | [COMPATIBILITY_MATRIX.md](COMPATIBILITY_MATRIX.md), [STORAGE_INTEGRATION.md](STORAGE_INTEGRATION.md) |
| What was fixed? | E.3 hid the typed frequency during RX. "(status)" was untranslated. The adapter lost "not recorded" destinations, lost favorites above id 271, and reloaded RX messages as SENT. `m17s_put` scanned the area twice. The endurance harness was quadratic. The Windows launcher name had the wrong case. The 22A sentence on encoder equality overstated. E.3 tests skipped silently in CI. | [PR_REVIEW.md](PR_REVIEW.md) |
| Can E.3 and Messenger V2 coexist in Lean? | **Yes** (BUILD, SIMULATION). Configuration D, Lean + E.3 + V2: flash 669,864 B (74.34 %), RAM 165,320 B (78.18 %), UI stack 640 B free, stack gate PASS, no warnings. | [BUILD_MATRIX.md](BUILD_MATRIX.md) |
| What do they cost together? | +26,080 B flash and +736 B RAM over Lean. E.3 alone is +3,664 B flash, and V2 alone +22,428 B flash and +736 B RAM. | [MEMORY_REPORT.md](MEMORY_REPORT.md) |
| Is it within budget? | Yes. D leaves 198,488 B flash and 37,944 B RAM above the 32 KiB and 8 KiB reserves. | [MEMORY_REPORT.md](MEMORY_REPORT.md) |
| Is it reproducible? | Yes. D was built twice from independent clean worktrees and both images have SHA-256 `d372162e…`. A third build, in the evaluation run, gave the same hash. | [REPRODUCIBILITY.md](REPRODUCIBILITY.md) |
| Storage endurance | The full 500k campaign **PASSED** in one run: 23.4 min, 2,000 restarts, 1,000 power cuts that landed, 0 lost or wrong records. This is SIMULATION with one seed. The Phase 18B record (INCOMPLETE) is unchanged. | [STORAGE_INTEGRATION.md](STORAGE_INTEGRATION.md) |
| Tests | Every suite passed. All skips are itemised, and no flaky test was seen. | [TEST_RESULTS.md](TEST_RESULTS.md) |
| UI | 120 screens with simulator checks: D, E and E.3 with V2, E.3 with V2 off, Messenger states, EN/HE, dark/light. All passed and were inspected. | [gallery](../development/ui-previews/phase25-1/GALLERY.html) |

## What stays open

- **Hardware:** everything. See the plan with groups A–F ([HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md)).
  Group A needs only the owner's one DM-32UV and no transmission.
- **Storage on a radio:** blocked until the owner approves a flash area (IR-18B-2).
- **E.3 as a daily home:** "Last heard" is misleading (KI-25.1-1). It also needs hardware readability checks and an
  owner decision.
- **V2 in Lean:** memory does not block it. It needs hardware group A and an owner decision.
- **Audio:** the 1600 start-up click comes from the encoder's zero first frame (A07). The limiter at 16000 is a
  reproduced study and is not in production. The self-listen module is not in the firmware. The c2fx table licence
  is still open.
- 12 known issues ([KNOWN_ISSUES.md](KNOWN_ISSUES.md)) and 8 new register rows ([INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md)).

Hebrew report: [REPORT_HE.md](REPORT_HE.md). Offline dashboard: [INTEGRATION_DASHBOARD.html](INTEGRATION_DASHBOARD.html).
