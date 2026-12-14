<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Phase 11.4: home screen design E

Status: IMPLEMENTED, BUILD_VERIFIED, HOST_VERIFIED, SIMULATION_VERIFIED. Not HARDWARE_VERIFIED: nothing was flashed.

## Summary

Design E is design D with four changes, all from data the radio already holds. It is `CONFIG_M17LINK_HOME=5`.
The experimental profile builds it. Integration keeps D (`CONFIG_M17LINK_HOME=4`), and daily has no M17LINK home.

| Profile | Home | Change in this phase |
|---|---|---|
| m17link-daily | RadioFoundry's own | none (image identical apart from the build stamp) |
| m17link-integration | D | none to the home code |
| m17link-experimental | E (was C) | `firmware/scripts/build_profiles.sh`, `UI3_EXP` |

## What E changes from D

| Area | D | E | Data source |
|---|---|---|---|
| Messages panel | the newest received message | the newest message either way; my own shows "Me to CALL, age", its text and its status | `msgr.inbox[0]`, `msgr.sent[]` (first to one station) |
| Status of my message | not shown | the words of Sent: sent, awaiting receipt, delivered, delivery unknown, not sent | `msg_status()` in `m17link_ui.c` |
| Link line | "Link not reported" always | "Average from CALL: -NN dBm", only when this radio measured that station | `ui_svc_m17_linkq()`, `UI_LQ_RSSI_AVG` |
| Signal line | "Signal -95 dBm" | "Signal now -95 dBm" | `radio_view_t.rssi_dbm` |
| Hebrew UI | lines drawn left to right | E's own lines go through the bidi layer and right-align; a value with a minus sign is drawn separately so it stays "-85 dBm" | `m17h_utf8_to_display`, `m17h_disp_level` |

Rules kept from D:

- "delivered" only from the station's receipt (`M17L_MSG_DELIVERED`). A message that asked for a receipt and
  got none in 2 minutes reads "delivery unknown". Nothing is sent again by itself.
- The current signal is labeled "now". It is never shown as a station's value. The station's value is an average
  over its transmissions, measured by this radio, and only appears when the collector has one.
- No BER, no SNR, no distance, no link score. A missing value is left out, not shown as a placeholder number.
- A message to everyone (broadcast) is not shown as "my message": it has no receipt and no conversation.

## States compared

The comparison renders the original home, A, B, C, D and E, plus D and E in the Hebrew UI, in six states. That
is 48 images, all from real uiSim builds.

| State | Script (uiSimDM32, map D) |
|---|---|
| 1-idle | nothing received or sent |
| 2-incoming | link-quality fixture on, a report and a message from 4X1ABC |
| 3-awaiting | 2, then a quick reply to 4X1ABC (it never answers receipts) |
| 4-delivered | the same with N0PEER, which answers receipt requests |
| 5-unknown | 3, then 121 s |
| 6-no-lq | link-quality fixture off: E leaves out the average line |

Simulated values: the "Average from" figures come from the simulator's `m17lq:full` fixture, and -95 dBm is the
simulator's default signal. Neither is a measurement. The screens show where real values would go.

Files: `docs/development/ui-previews/phase11/home/` (`sheet_all_designs.png`, one PNG per design and state, and
`manifest.json` with the build flags and the exact scripts).

## Recommendation

E for the next integration candidate. It answers the question the operator has after sending ("did it arrive?")
on the screen they return to, without a new screen. It removes D's fixed "Link not reported" line. D stays in
integration until Shahar decides, because the home screen is a visible change.

## Costs

| Measure | D (integration) | E (experimental) |
|---|---|---|
| Flash, whole image | 751,108 B | 751,640 B (+532 B) |
| RAM (.data + .bss) | 184,200 B | 184,200 B (no persistent addition) |
| UI task stack free (stack-check) | 392 B | 392 B |

E adds no static state. Its locals are on the UI task's draw path (`draw_mine`, `draw_heard_lq`, `value_line`;
48 to 64 B buffers each, not nested). The draw path is not the UI task's deepest, so the 392 B headroom is
unchanged (target: at least 384 B).

## Tests

| Test | What it checks | Result |
|---|---|---|
| `make run-m17l-input` (tests/host) | four builds of `m17lInputTest`: D, E, messaging off, layout B | 172, 174, 129, 172 checks, 0 failed |
| `m17lInputTestE`, flow "home E" | after "delivery unknown", Home shows "unknown" and "now" | passed |
| uiSim renders | all 48 images drawn, `expect:screen=home` in each | passed |
| firmware builds | integration and experimental, zero warnings | passed |

## Reproduce

```
firmware/scripts/sync_tree.sh
cd firmware/_work/pr/tests/host
make -s -B uiSimDM32 M17L_HOME=5            # E; M17L_HOME=4 for D, UI_LANG=he UI_LANG_DEFAULT=he for Hebrew
./uiSimDM32 --geom 240x320 --map D --scale 1 --script "<state script from manifest.json> expect:screen=home" --out e.png
make run-m17l-input
firmware/scripts/build_profiles.sh m17link-integration m17link-experimental
```

## Known limits

- D (integration) keeps its left-aligned lines in Hebrew, where "Signal -95 dBm" reads "dBm 95-" in a
  right-to-left run. E fixes that for its own lines. D is unchanged on purpose: integration keeps D as it was.
- "Heard" comes from station reports (`msgr.stations`). A station that only sent a text is not "heard" there.
