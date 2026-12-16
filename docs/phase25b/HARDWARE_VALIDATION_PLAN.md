<!-- SPDX-License-Identifier: MIT -->
# Phase 25B: hardware validation plan

Status of every item: **NOT VERIFIED**. This session did not flash, connect to or transmit with any radio. The owner
runs this plan, on a radio and with a second M17 station, under the owner's licence and the local rules.

Image: `m17link-preview` from commit 9d5e996 or later (SHA-256 of the 9d5e996 build:
`e0fe5ed74e5cd65a615c41b7c6d795ae551a0736fccdb42ef0f571c394593129`). Keep the stock image and the last known good
image at hand.

## Without transmitting

| # | Check | How | Pass |
|---|---|---|---|
| H1 | Start-up | Power on | Boot screen A shows "M17 LINK", "Preview 1", the version; the home follows with no extra wait. Note the time from power-on to the home, and compare with Lean |
| H2 | Home, nothing heard | M17 channel, no traffic | "Last heard  Nobody yet"; the meter moves with the noise or shows "--" |
| H3 | Keys | Menu: OK 8 | The M17 screen with rows 1–7; Back returns to the menu, holding Back returns home |
| H4 | Mode | OK 8 2 twice | The value changes 3200 → 1600 → 3200; the home's chip follows |
| H5 | Hebrew | Settings > Display > Language > Hebrew | Every Preview screen right-aligned, no cut letters, the Everyone row keeps its space |
| H6 | Light theme | Settings > Display > Theme | Readable in daylight |
| H7 | Stack | Debug link `stack` view after 10 minutes of use | UI task free ≥ 384 B |

## Receiving (the second station transmits)

| # | Check | Pass |
|---|---|---|
| H8 | A voice call from station X | During the call: "Receiving X" and "Voice". After it: "Last heard X", its age, and an average if the collector has one |
| H9 | A voice + data call | "Voice + data" while receiving |
| H10 | A text from station Y after X's call | Last heard names Y |
| H11 | 11 minutes without traffic | The callsign is dimmed and the average disappears |
| H12 | Weak signal | The meter and the average match the signal; nothing is invented when there is no reading |

## Transmitting (owner only, `--allow-rf` rules)

| # | Check | Pass |
|---|---|---|
| H13 | Send a text from Chats | Sent only after selecting Send; the states (queued, sent, delivered or unknown) match what happened |
| H14 | Voice at 1600 after OK 8 2 | The other station decodes voice + data 1600 |
| H15 | Quick reply | Opens in Write; nothing is sent until Send |

Record results in a copy of this table with the date, radio, image SHA-256 and the second station's setup.
