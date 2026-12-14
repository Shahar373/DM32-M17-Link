<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Phase 11.6: link quality on the radio's screens

Status: the list change is IMPLEMENTED, BUILD_VERIFIED, SIMULATION_VERIFIED. The per-message snapshot is
DESIGN_ONLY. No value here is HARDWARE_VERIFIED: the receiver's numbers on the air are a bench question.

## What the radio measures and shows

Source: `m17link_apps/m17l_lq.c` (collector; the receiver's taps) and `ui_svc_m17_linkq()` (one station, each value
with a validity flag). Spec: `docs/architecture/LINK_QUALITY_BACKEND.md`.

| Value | Unit | Screen | Shown as | Missing |
|---|---|---|---|---|
| Last signal of the station's last transmission | dBm | Link quality list, station screen | "-83 dBm, 1m" (list), "Signal: -83 dBm" with "heard 1m ago" (station) | "no data" / "not reported" |
| Recent average over its transmissions | dBm | station screen; Home E | ", recent average -85 dBm"; Home E "Average from CALL: -85 dBm" | left out |
| Bits corrected by the decoder | count and % | station screen | "N of M (x.x%)" | "not reported" |
| Frames lost (frame-number gaps) | count and % | station screen | "N of M (x.x%)" | "not reported" |
| Counts halved in a long transmission | flag | station screen | the note that percentages stay accurate | — |
| Signal on this channel now | dBm | Home D ("Signal"), Home E ("Signal now") | "-95 dBm" | "-" |

Not shown anywhere, by rule: BER (no known data to compare against; corrected bits are not a BER), SNR (the radio
does not report one), distance (not derivable from these values), and any score or "quality" number.

## Current against historical

A station's values describe its last transmission, which may be minutes old. The current signal on the channel is
a different reading. Phase 11 rules:

| Rule | Where it holds |
|---|---|
| The current signal is labeled "now" | Home E ("Signal now") |
| A station's value carries its age | station screen ("heard 1m ago"); Link quality list (new in Phase 11: "-83 dBm, 1m") |
| The current signal is never given a station's name | Home D and E draw it on its own line |
| A station's average is shown only when measured | Home E checks `UI_LQ_RSSI_AVG` |

Change in this phase: the Link quality list showed "4X1ABC  -77 dBm" with no age, which could read as the signal
now. It now adds the age from `UI_LQ_AGE`. Cost: a few dozen bytes of flash; no RAM.

## Per-message snapshot (investigated, not built)

Question: should each received message keep the link values seen while it arrived?

| Option | Per message | Inbox (12) | Inbox and Sent (20) |
|---|---|---|---|
| Full transmission record (`m17l_lq_tx_t`) | 44 B | 528 B | 880 B |
| Compact: average and minimum signal, frames, frames lost, corrected-bit ratio, flags | 12 B | 144 B | 240 B |
| Minimal: last signal (int16) and a valid flag | 4 B | 48 B | 80 B |

Sizes are from the radio's compiler (`csky-elf-gcc -mcpu=ck803s`): `m17l_lq_tx_t` is 44 B and `m17l_msg_t` is 112 B.
Sent messages have no reception, so only the inbox needs a snapshot.

Attribution holds for a voice+data message: the transmission's source comes from its LSF, which is the message's
sender. A packet carries only a signal sample (`m17l_lq_packet`), so the minimal option is all a packet can fill.

Recommendation: the minimal option (48 B) when Shahar wants it, behind its own switch. The RAM headroom is
27,256 B in integration, but each addition is reported (11.11). Not built in this phase: the value is small until
the receiver's numbers are checked on the air.

## Tests

| Test | Result |
|---|---|
| `make run-m17l-lq` (scaled, full, none fixtures) | passed |
| uiSim Link quality list with `m17lq:full`: row reads "-83 dBm, 1m" | passed (render checked) |
| Home E with and without a measurement (`docs/development/ui-previews/phase11/home/`, states 2 and 6) | passed |

The fixture numbers (`m17lq:full`) are the simulator's. They are not measurements.
