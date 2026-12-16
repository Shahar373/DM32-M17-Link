<!-- SPDX-License-Identifier: MIT -->
# Phase 25B: home design E.3, final

Evidence: **SIMULATION** (uiSimPreview at 240x320, SYNTHETIC stations and readings) and **HOST** (the C test of the
heard logic). Not checked on a radio.

Sources: `firmware/rf_tree/core/ui/m17l_home_e3.c`, `m17l_e3_heard.h` (new).

## KI-25.1-1: Last heard was wrong

Before Phase 25B the Last heard row read only the messenger's station table. That table holds status, position,
battery and telemetry **reports**. A text message or a voice call never reached it, so the home could show "Nobody
yet" beside "12 new", or name a station that sent a report an hour ago while another one was talking.

Now the row takes the **newest** of every source the radio decodes itself (`e3h_newest`):

| Source | What it records | Kind |
|---|---|---|
| Link-quality collector (`m17l_lq`) | a stream whose LSF named its source; a packet with a valid CRC | STREAM, PACKET |
| Messenger inbox | the newest received message | TEXT |
| Messenger station table | the newest report | REPORT |

A tie goes to the first source in that order. A broadcast address is never shown as a station. A transmission whose
source was never decoded is never attributed to anyone.

## States

Each state is drawn by the simulator and checked by `tests/preview/test_preview_sim.py` (case name in brackets).

| State | What the row shows | Checked |
|---|---|---|
| Nothing heard | "Last heard  Nobody yet" | `heard_none` |
| Receiving now | "Receiving 4Z5XYZ" and the stream type (Voice, Voice + data, Data). No average, no age. | `heard_rx`, `heard_rx_vd` |
| Receiving, source unknown | "Receiving  Unknown station" | code path; no simulator command makes an M17 call without a source |
| Heard, under 10 minutes | callsign, age ("5s ago"), and, when the collector has it, "Average from 4Z5XYZ -79 dBm 1/250 lost" | `heard_after`, `heard_fresh_avg`, `heard_text` |
| Heard, older than 10 minutes | callsign dimmed, its age, **no** average | `heard_stale` |
| Heard, no measurement | callsign and age, no average line | `heard_noavg` |
| Newer source wins | a text after a report names the text's sender | `heard_newest` |
| No signal reading | the meter shows "-- dBm", never a guessed level | `meter_missing` |

Rules kept from Phase 25A: no distance is ever inferred from a signal level; nothing is shown that the radio did not
measure; an average is labelled as an average and named after its station.

The age uses `e3h_age`, which treats a stamp slightly ahead of the clock as 0 and survives the 32-bit wrap (the host
test checks both).

## Other fixes on the home

| Issue | Change |
|---|---|
| KI-25.1-2 | The VFO row follows the same RTL alignment as the channel row. The codec chip still shows the radio's **own** transmit mode; what is being received is now spelled out in the heard row. "TX" stays an untranslated abbreviation by design. |
| KI-25.1-3 | Not a display defect: a channel name holds 16 bytes, so 8 Hebrew letters. Documented in [HEBREW_AUDIT.md](HEBREW_AUDIT.md). |

## Flicker

The home redraws only when its content changes. `tools/phase25b/stress_nav.py` draws the home three times, 50 ms
apart, in each of three states (quiet, last heard, receiving) and compares the frames. They were identical in every
run ([PERFORMANCE.md](PERFORMANCE.md)). A changing age ("0s ago" to "1s ago") is a real change, not flicker.

## Pictures

[docs/development/ui-previews/phase25b](../development/ui-previews/phase25b/index.html), group Home: normal, weak,
strong and missing signal, nothing heard, receiving, receiving voice + data, last heard with average, last heard from a
text, last heard 11 minutes ago, GPS clock, a new message. Before/after pairs (Phase 25.1 D vs Preview) are in
[before_after.html](../development/ui-previews/phase25b/before_after.html).
