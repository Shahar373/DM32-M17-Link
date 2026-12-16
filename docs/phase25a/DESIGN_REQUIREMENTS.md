<!-- SPDX-License-Identifier: MIT -->
# Phase 25A: design requirements for home design E.3 (Technical)

The owner chose concept **E.3 Technical** for a new home screen on the DM-32UV (240x320 color LCD, keypad).
This page lists each requirement from the brief and where the implementation meets it. Evidence labels:
**HOST** (C compiled for this computer), **SIMULATION** (uiSim), **SYNTHETIC** (made-up data),
**BUILD** (firmware image built, not run), **HARDWARE** (none in this phase).

> The brief refers to a comparison image in which E.3 is the rightmost concept. **No image was attached to the
> session.** E.3 was designed from the written description only. The owner should compare the gallery with the
> concept image and list the differences ([KNOWN_ISSUES.md](KNOWN_ISSUES.md) K-01).

## Visual language

| Requirement | Implementation | Evidence |
|---|---|---|
| Black background, white primary text, gray secondary | `ui_col.bg`, `ui_col.fg`, `ui_col.dim` from the active theme | SIMULATION |
| Green RX, red TX, amber warnings | `ui_col.rx`, `ui_col.tx`, `ui_col.warn` only | SIMULATION |
| Thin separators | 1 px `ui_col.line` rules between sections | SIMULATION |
| No rounded cards, gradients, shadows, neon, large icons or animations | Text, 1 px rules and square segments only. Nothing moves except values. | SIMULATION |
| Information never depends on color alone | Each colored item also has a word: "Receiving", "TX", "1 new", "delivered", "channel busy", "RX only", "-- dBm" | SIMULATION |
| A natural evolution of Design E | E's sections are kept in the same order (place, frequency, name, mode, last heard, messages). E.3 adds the RSSI meter and a technical mode row. | SIMULATION |
| Light theme readable | Same code. Colors come from the theme. | SIMULATION (gallery `light`) |

## Content

| Area | Required | Done | Notes |
|---|---|---|---|
| Status bar | Keep the traditional strip (state, mode, GPS, USB, battery, unread) | RadioFoundry's strip, unchanged | E.3 does not redraw it |
| Clock | HH:MM only when a valid time exists | `HH:MM UTC` only when the GPS is on **and** has a fix | No GPS, GPS off or no fix: no clock is shown |
| Battery | No unsupported percentage | The strip's own battery icon and percentage (the existing battery model) | Unchanged |
| Zone, position | Zone name, channel n/total | Place row | VFO: "VFO A/B" in amber and the step |
| Frequency | Prominent, left-aligned, full precision | `large` font, `sb_freq` (same formatting as RadioFoundry), "MHz", split offset at the right | TX shows the TX frequency and "TX" |
| Name | Long, empty, VFO | Medium font. Empty name shows "CH n". VFO shows the TX side or "Shift Off". | Channel names are stored in 16 characters |
| Mode M17 | CAN, codec, destination | `M17  CAN 3  V 3200  →ALL`, `V+D 1600` | Read from the view and the M17 settings |
| Mode FM | Bandwidth, tones | `25k` / `12.5k`, `T/R 88.5`, `T 88.5`, `R 88.5` | Tones only when set |
| Mode DMR | CC, TS, TG | `CC1  TS1  TG 3100  <name>` | |
| Air band | AM reception | `AM  Air Band AM  SQ5`, with "RX only" | Receive only |
| Host data | Data only, no implied autonomy | "Host Linked  RX n  TX m", "Host TX armed" in amber, "on air" while sending | Only what the host link reports |
| Signal meter | Segmented, green RX, gray inactive, numeric RSSI, invalid and stale states, no flicker | 20 segments of 3 dB, hysteresis, "-- dBm", "Power saving", TX elapsed and time-out | [SIGNAL_METER.md](SIGNAL_METER.md) |
| Last heard | Callsign, age, historical average, quality | Callsign, age, "Average from CALL  -85 dBm  2/250 lost" | Only fields the link-quality collector reports |
| Messages | Unread, preview, sender, age, outgoing status | Newest message either way. Words from the Sent list. | [DYNAMIC_STATES.md](DYNAMIC_STATES.md) |

## What E.3 must not do (brief, verbatim intent)

| Rule | How it is kept |
|---|---|
| No invented time | Clock only from a GPS fix with the GPS on |
| No GPS fix shown when unavailable | Clock and the strip's GPS icon follow `ui_svc_gps_power()` and the fix |
| No invented S-units | Relative RSSI meter in dBm, scale -120 to -60 dBm, as RadioFoundry's FM meter. No "S" anywhere. |
| No TX power shown as measured | TX shows elapsed time and the time-out timer only |
| No BER, SNR, distance or link quality invented | None shown. Frame counts are counts, not a score. |
| Local reception is not confused with remote history | "RSSI" (now, here) and "Average from CALL" (this radio's history of that station) are separate sections with separate words |
| SENT is not shown as DELIVERED | `ui_m17a_msg_status()`, the Sent list's own words: "delivered" only after a receipt |
| No fictional message when the inbox is empty | "No messages yet" |
| No duplicate Messenger V2 code | E.3 reads the messenger's lists through its existing accessors |
| No new RF or modem functionality | The home reads `radio_view_t` and the UI services. It writes nothing. ([TEST_RESULTS.md](TEST_RESULTS.md) T-10) |
| No change to the default home in daily, integration or lean | E.3 is `CONFIG_M17LINK_HOME=6`, which no profile selects. Images of the standard profiles are byte-identical to `develop`. ([MEMORY_REPORT.md](MEMORY_REPORT.md)) |

## Design-only proposals (not implemented)

The brief allows proposals for further pages. None was implemented, and no key binding was added: each would need
a conflict review of the DM32 key maps (A and B layouts, Hub shortcuts, long presses) first.

| Proposal | Content | Data available today | Open questions |
|---|---|---|---|
| Radio diagnostics page | RSSI now and its last 60 readings as a strip, squelch level, battery voltage, receiver asleep flag, host-link counters | RSSI, squelch, battery, host link: yes. History: would need a small ring buffer (60 B) | Where to open it from without a new key; refresh rate |
| Last heard stations | The messenger's station list: callsign, age, average RSSI, lost frames, newest first | Yes (`msgr.stations`, link quality) | Overlaps the messenger's conversations list; may belong there |
| Reception detail | For the station being received: caller, destination, CAN, stream type, RSSI now, average, frames lost this call | Mostly yes; per-call lost frames would need the collector's counters reset per call | Must not hide RadioFoundry's call lines |

Recommendation: keep the home as it is and add "Last heard stations" as a row in the existing M17 menu if the owner
wants one of these.
