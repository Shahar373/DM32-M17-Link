<!-- SPDX-License-Identifier: MIT -->
# Minimal first field pilot

**Plan only. Nothing here was run and nothing here is approved.** It tests whether the measuring works, not how far the
radios reach. It replaces neither the [full protocol](FIELD_PROTOCOL.md) nor the
[hardware acceptance plan](../HARDWARE_ACCEPTANCE.md), whose stages and safety rules come first.

## Before anything is transmitted

Every line needs a yes. A missing one stops the pilot.

- The open findings of Session 7's review that the [hand-off](HANDOFF.md#open-findings) lists are closed or the owner
  accepts them.
- The owner approves this pilot, with date, in writing.
- The hardware acceptance stages required for the installed firmware are done.
- Licence, frequency, power setting and identification are settled; both operators know how to stop.
- Both ends stand still for every transmission. Nobody operates a screen while driving.
- Field sheets (CSV, [columns](FIELD_PROTOCOL.md#logs)) and one time reference for both operators.
- Position sharing set as each operator wants it; refused means the lab shows no coordinates for that station.
- Offline map package installed and checked; its attribution shown. Without one the pilot still runs.

## Transmissions

| Stage | Where | Mode | Per direction | Total |
|---|---|---|---|---|
| P1 | under 100 m, in sight | IMBE 4400 | 5 voice words, 3 numbered texts | 16 |
| P2 | one stop near 1 km, clear path | IMBE 4400 | 10 voice words, 5 numbered texts | 30 |
| P3, optional | same stop as P2 | Codec2 3200, then Codec2 1600 | 10 voice words each | 40 |

46 transmissions, 86 with P3, not counting acknowledgements. About an hour on site, an estimate.

Word lists: `fieldplan.word_list(seed, count)`, a new seed per row and direction (for example 101, 102, …). The
listener does not see the list. Each transmission says its sequence number first, then the word.

Markers: `checkpoint 0.1 km voice=10` and `checkpoint 1 km voice=20`, totals for both directions of the IMBE rows. Put
each P3 codec in its own experiment.

## Stop rules

- Stop after P1 if the two sheets cannot be reconciled, clocks differ by more than 2 s without a known offset, or a
  radio behaves unexpectedly.
- Stop at once on any stuck transmission, unexpected keying, or a setting that changed by itself.
- No retries to "improve" a number. A repeated text is a new row.

## Pass criteria: of the method, not of the link

1. Every declared transmission ends as received, not received, or unknown, and unknown is under 10 %.
2. No transmission is counted twice when both ends (and the SDR, if present) logged it.
3. Each measurement has a position class; the unlocated ones have a reason.
4. The report opens, names the evidence category `HARDWARE`, and says **insufficient evidence** where samples are few.
5. Both radios' settings at the end equal those recorded at the start.

## What must not be concluded

No range, no maximum, no codec ranking. Ten words cannot reach the 80 % lower bound the full protocol asks for
(10 of 10 voice calls give about 66 %, and "met" needs 20), so the report will say the sample is too small. That is correct. The next step after a clean
pilot is a reduced campaign from the full plan, approved separately.
