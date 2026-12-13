<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The DM32-M17-Link Authors -->
# Home screen comparison: RadioFoundry's own, A, B, C, D

Five idle home layouts, shown with the same radio state. Pick with `CONFIG_M17LINK_HOME`:

| Value | Layout |
|---|---|
| 0 | RadioFoundry's own |
| 1 | A |
| 2 | B |
| 3 | C |
| 4 | D |

Nothing changes the daily image until Shahar picks one: m17link-daily keeps RadioFoundry's home, and
m17link-experimental has C. Calls, TX, refusals, monitor, scan, hotspot and dual watch keep RadioFoundry's own
screens in every layout.

![Home designs, same radio state](ui-previews/session3/review/home_comparison.png)

Rows: M17, FM, DMR channel. Columns: RadioFoundry's own, A, B, C, D. Every layout shows the same simulated state:
three messages and a station report (4 new), and 4X1ABC heard 3 s ago at −95 dBm (the simulator's RSSI). The
build and keys of each shot are in `ui-previews/session3/review/manifest.json`. The images are also in the
self-contained [RADIO_UI_REVIEW.html](ui-previews/session3/RADIO_UI_REVIEW.html).

## What each shows

| | RadioFoundry | A minimal | B technical | C balanced | D communication first |
|---|---|---|---|---|---|
| Channel | number + name, large | name, very large | name, medium | name, large | frequency large, name medium |
| Frequency | with shift and tones | yes | row | yes | large, the first thing |
| Mode | the talk target line (TG, CAN) | chip (M17 · Voice 3200) | row | chips | chips (M17, V 3200 / V+D 1600, PC, TX state) |
| Messages | — | "4 new messages" at the bottom | "4 new of 4" | "4 new messages" | a panel: count pill, sender and age of the latest, a Hebrew preview |
| Last heard | — (its own "No activity yet") | — | row | "4X1ABC, 3s ago" | "Heard 4X1ABC, 3s ago" |
| Signal / link | — | — | RSSI row, "Link: Unavailable" | — | "Signal −95 dBm  Link not reported" |
| Host link, battery, TX | — | — | rows | warning chips only | chip for PC and TX state |

## Comparison

| Criterion | RadioFoundry | A | B | C | D |
|---|---|---|---|---|---|
| Read at arm's length | good | best | poor (small rows) | good | good (frequency) |
| Messages at a glance | no | count | count | count | count, who, preview |
| Who was heard | no | no | yes | yes | yes, with signal |
| Technical checks (RSSI, host, battery) | no | no | yes | no | partial |
| Honest about missing data | — | — | "Unavailable" | — | "not reported" (never estimated, no distance) |
| Presses to read the newest message | OK 8 + row | same | same | same | same |
| Flash (experimental image) | 0 | not measured separately | not measured separately | +1,136 B | +1,612 B (C + 476 B) |
| RAM | 0 | 0 | 0 | 0 | 0 |
| UI stack | 400 B free in every layout (`make stack-check`) | | | | |

## Recommendation

- **D** if M17 messaging is the radio's main use. It is the only layout that shows *what* arrived, and from whom,
  without opening the inbox. It costs 476 B more than C.
- **C** as the general daily layout. It is calmer, and the channel name stays the largest item.
- **B** for test sessions (bench, field checks). It is the only one that shows host link, battery and TX state
  as rows.
- **A** for glove use or a radio used mostly for listening.

Until Shahar decides, the daily image keeps RadioFoundry's home. It is a build switch, with no code change.

## How to regenerate

```bash
python3 tools/radio_ui/session3_review.py
```

It rebuilds the simulator once per layout and writes the PNGs, the comparison sheet, `manifest.json`, the PDF and
the HTML page.
