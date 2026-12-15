> **Superseded (Phase 16).** Historical hand-off. Current: [docs/phase16/HANDOFF.md](../phase16/HANDOFF.md).

<!-- SPDX-License-Identifier: MIT -->
# Phase 11 handoff for ChatGPT (architecture and review)

Branch `claude/eloquent-meitner-ukhjdw`, draft PR #2, not merged. The earlier commits are kept as they were: Phase 9 candidate `b8aa29b`, head `8c52bed`, diagnostic baseline `fef59f1`, Phase 10 `b848b35` and head `affdf56`. No history was rewritten. Nothing was flashed or transmitted, and no hardware, serial port, real Telegram or Raspberry Pi was used. No firmware binary was published.

## What changed (radio)

| Area | Change | Overlay / file | Label |
|---|---|---|---|
| Splash | black screen, 84 px badge, "shahar" | 0303 | SIMULATION_VERIFIED |
| Hebrew | 1325 of 1325 applicable keys of the integration build; two rows shortened | 0304, 0307 | SIMULATION_VERIFIED |
| RTL and input | the brief's 20 sentences against UAX #9; word delete, RAM draft, two-step Discard | 0305, `m17h_*` | HOST_VERIFIED |
| Home E | own message with its status, signal now vs heard average, RTL-safe values | `m17l_home.c` | SIMULATION_VERIFIED |
| Messaging | conversations by station, threads, "awaiting receipt" / "delivery unknown", two-step Delete and quick-reply Delete/Restore | 0305, `m17link_ui.c` | SIMULATION_VERIFIED |
| Link quality | each station's row shows the age of its values | `m17link_ui.c` | SIMULATION_VERIFIED |
| Voice messages | fixed-pool store (6 KB), simulator-only screen | `m17l_vmsg`, 0306 | HOST_VERIFIED, not in any image |
| Settings | versioned TLV record, migration, power-cut tests on the RAM flash model | `m17l_settings` | HOST_VERIFIED, not in any image |

Gateway: `/approve all` is removed (GATEWAY_DECISIONS.md, decision 1). CI now builds, preflights and stack-checks m17link-integration, and fails if the UI task has less than 384 B free.

## What to review first

1. `firmware/rf_tree/core/m17link/m17link_ui.c`, the `CONFIG_M17LINK_MSG_UX` blocks: `msg_status`, `cv_newer` (wrap-safe ordering), `rd_enter`/`qa_enter` (each visit asks again), the RAM draft.
2. `firmware/rf_tree/core/ui/m17l_home.c` `HOME == 5`: "Signal now" is the radio's current RSSI, and "Average from X" is the link-quality average of the last heard station. Are the two kept apart clearly enough?
3. `firmware/apps/m17l_settings.c`: the decode rules (a malformed record gives nothing, never a mix), and the never-kept tags.
4. `firmware/apps/m17l_vmsg.c`: eviction and the cut flag.
5. docs/phase11/GATEWAY_DECISIONS.md: the three DESIGN_ONLY designs (token expiry, radio identity, Host allow-list) and the DELIVERY_UNKNOWN plan.

## Decisions taken in Phase 11 (please confirm or overrule)

| # | Decision | Alternative |
|---|---|---|
| P1 | "delivery unknown" after 2 minutes without a receipt, never resent by itself | resend once (risks a duplicate transmission) |
| P2 | Sharing position/battery and answering receipts are never persisted: off at every power-up | persist them (convenient, but the radio would put more on air after a reboot without a fresh choice) |
| P3 | The draft lives in RAM only (81 B) | flash (needs an approved area) |
| P4 | Home D stays integration's home; E is in experimental | E in integration |
| P5 | The voice message pool is 6 KB in the prototype (15 s of 3200 or 30 s of 1600) | larger, if RAM allows: 27 KB is free in integration |
| P6 | A new overlay per fix (0307) rather than regenerating 0304 | regenerate (fewer overlays, more churn) |

## Questions for you

1. Gateway DELIVERY_UNKNOWN: a new final state (a schema and API change), or SENT/FAILED with a `delivery` field next to it?
2. Should Home D get E's RTL-safe value drawing now ("dBm 95-" in Hebrew, KNOWN_ISSUES 1), or should D be dropped in favor of E?
3. Settings persistence: append fields to RadioFoundry's settings ring (needs upstream agreement), or ask for an M17Link area?
4. The English labels that are cut (KNOWN_ISSUES 2, 3): worth a catalog-wide change now?
5. Radio identity: is there a unique ID the HR-C7000 platform exposes that GET_INFO could report?

## Reproducing

docs/phase11/REGRESSION_REPORT.md lists every command and its result.
