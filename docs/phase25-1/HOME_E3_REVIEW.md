# Phase 25.1: Home design E.3 review (Phase 25A)

**Labels:** SIMULATION (uiSim with the integrated sources, synthetic values), BUILD (C-SKY images). E.3 has not been
seen on a radio's screen (HARDWARE NOT VERIFIED). **E.3 is not the default in any profile** (selected only with
`CONFIG_M17LINK_HOME=6`; daily has no home layout, integration/lean/lean-net use D (4), experimental uses E (5)).

## 1. Design intent vs implementation

| Intent | Implementation | Assessment |
|---|---|---|
| Minimalist, technical, handheld look, 240×320 | flat panels, rules between sections, no cards, no gradients, no animation | met (SIMULATION renders) |
| Clear frequency hierarchy | large frequency, channel name below, then mode/codec chips | met |
| Compact status | one line of mode, colour code/CAN, codec, destination | met |
| Horizontal segmented signal meter | 20 segments, −120…−60 dBm scale, outlined segments when no reading | met; meter logic unit test 3868 checks |
| English and Hebrew | labels right-aligned in Hebrew, numbers left to right, parentheses mirrored | met, with KI-25.1-2 (VFO name row left-aligned in Hebrew, "TX" label untranslated) |
| Missing data honest | "-- dBm" with outlined segments; no clock without a GPS fix; "Nobody yet"; "No messages yet"; "awaiting receipt", never "delivered" before a receipt; no power figure during TX | met |

## 2. State coverage (Phase 25.1 gallery and Phase 25A renders)

| State | Covered by | Note |
|---|---|---|
| Idle, M17 | `h01_idle` | |
| Voice 3200 | `h02_rx` (receiving at V 3200) | the Phase 25A "04" render was identical to idle (H5) |
| Voice + data 1600 | `h03_1600` | codec switched in M17 settings, then a voice+data stream |
| Data-only indication | not a separate home state | the radio has no data-only home indication; host activity shows via "Host connected" (Phase 25A render 15) |
| FM, DMR, air band AM (RX only) | `h04_fm`, `h05_dmr`, `h06_air` | |
| Empty / incoming / sent / delivered messages | `h07_empty`, `h08_incoming`, `h10_sent`, `h11_delivered` | |
| Unknown delivery status | Messenger `m_31-uncertain` (Chats) | the home shows "awaiting receipt" until a receipt or a failure |
| Weak / strong / missing signal | `h12_weak`, `h13_strong`, `h14_nosig` | |
| Battery saving | `h15_sleep` | "Power saving", "-- dBm" |
| GPS unavailable / active without fix / fix | default (no GPS line), `h16_gps_search`, `h17_gps_fix` | clock only with a fix |
| Long channel name | `h18_long_name` | cut at 16 characters without an ellipsis (KI-25.1-3) |
| Long callsign | `h19_long_call` (9 characters, the M17 maximum) | fits |
| Hebrew RTL, mixed | every state in Hebrew; `h20_mixed` | |
| Dark and light | dark: all; light: 6 states × 2 languages | |
| Incoming broadcast | `h09_broadcast` | |

All 120 screens of the Phase 25.1 gallery rendered with their simulator checks passing
([gallery](../development/ui-previews/phase25-1/GALLERY.html)).

## 3. Defects

| Id | Finding | Status |
|---|---|---|
| H1 | typed frequency digits hidden while an M17 stream is received | **fixed** in Phase 25.1 (+ test `entry_during_rx`) |
| H3 | "(status)" untranslated | **fixed** with the existing key `M17A_MI_T_STATUS` ("(מצב)"); no new key, no other image changes; lean + E.3 +60 B flash (measured by the reviewer; the Phase 25.1 matrix includes it) |
| H2 | "Last heard" counts only reports, not texts or voice calls (inherited from E) | open, KI-25.1-1 |
| H4 | VFO name row LTR in Hebrew; "TX" untranslated; codec label is the TX setting | open, KI-25.1-2 |
| – | long channel names cut without an ellipsis | open, KI-25.1-3 |

## 4. What prevents E.3 from becoming the daily home

1. No hardware evidence: readability in sunlight, contrast, and the meter's behaviour with real RSSI (hardware plan A-4).
2. H2 (misleading "Last heard") should be resolved first; it is visible on the main screen.
3. An owner decision: E.3 replaces D in which profile(s), and whether D/E stay selectable.
4. Memory is not a blocker: Lean + E.3 + Messenger V2 is within every budget ([MEMORY_REPORT.md](MEMORY_REPORT.md)).
