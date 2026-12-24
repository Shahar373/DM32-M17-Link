<!-- SPDX-License-Identifier: MIT -->
# Field experiment protocol

Status: **not yet run**. No distance has been measured. Simulation results say nothing about range.

The operator carries out every transmission. No software here keys a radio. Transmit only with a valid amateur licence,
on a frequency and power you may use, identify as required, and check the rules on encryption and message content.
The person at the mobile end does not operate screens while driving.

## Set-up

- **A:** mobile DM-32UV. **B:** fixed DM-32UV, with the Raspberry Pi 5 gateway (`with_pi`) or alone (`without_pi`).
- RSP1B: optional independent receiver at a fixed, recorded place. Never connected to a transmitter output.
- Before leaving, record: date, both device ids, firmware SHA-256, mode and codec, frequency, power **setting**,
  antenna type, height and orientation at each end, cable, location type, weather, and the clock offset of every
  logging device against one reference.
- Install the offline map package and confirm it covers the route.
- Do one dry run at under 100 m: all logs appear, times agree within 2 s.

## Runs

Nominal checkpoints: 1, 3, 5, 10, 15 and 20 km; extend to 25 and 30 km only if 20 km still passes. Record the actual
distance from both positions.

For each configuration (`with_pi`, `without_pi`): drive out through the checkpoints, then back, measuring both
directions at each stop. [examples/field-plan.csv](examples/field-plan.csv) lists all 48 runs with their word seeds
(`fieldplan.plan()`, also `GET /api/v1/lab/plan`). Where the order can bias (time of day, battery), repeat on another
day in the reverse order.

At each checkpoint, stationary, engine state noted, per direction:

1. Add the marker `checkpoint <km> km voice=<sent> position=<sent>` (for example `checkpoint 5 km voice=40 position=40`)
   with the numbers for **both directions together**.
2. **Voice:** 20 transmissions, one word each, from `fieldplan.word_list(words_seed)`. The listener has no list and
   writes what was heard, or nothing. Score with `fieldplan.score(sent, heard)`.
3. **Text:** 20 unique messages with distinct numbers in the text. Count delivery by unique id; note
   `DELIVERY_UNKNOWN` apart and do not resend it.
4. **Position:** 20 position reports with a fresh fix.
5. **Loss and recovery** (at the first checkpoint with losses, and one farther): move behind an obstruction, send
   until a failure, return, send every 10 s until success. Five cycles.

Without the Pi there is no automatic log: write each attempt on the field sheet (time, direction, sent, received),
then import it as `m17link.lab.record` lines with category `HARDWARE`.

The plan file's smaller defaults (5 messages, 5 positions) are for a quick scouting pass. A claim needs the counts
above.

## Modes

- Baselines: fixed M17 3200 and fixed M17 1600, each a separate experiment.
- Adaptive Link: **not available yet**. When it is, run it in the same campaign, alternating with the baseline at each
  checkpoint, then use the comparison view. Compare only experiments that follow the same plan.

## What counts

| Result | Criterion at a checkpoint |
|---|---|
| Voice range | lower 95 % bound of frame delivery ≥ 80 %, at least 5 transmissions, sent count declared; report word score beside it |
| Text range | lower bound of acknowledged ≥ 80 %, at least 20 unique messages |
| Position range | lower bound of valid positions received / sent ≥ 80 %, at least 20 |
| Recovery range | 95th percentile of recovery ≤ 30 s, at least 5 cycles |

With 20 samples even 20/20 gives a lower bound of 84 %; 19/20 gives 76 % and is shown as **too few samples**, not as a failure.
Use 40 samples where the result is near the threshold. A range is the farthest passing checkpoint with no failing one
before it, stated with sample counts, intervals, antennas, terrain and date. Publish no number from one run.

Where the frame counts are not available from the radio, voice range comes from the word score and the RSP1B decoder
log, and the frame criterion is reported as unavailable.

## After the day

Export CSV (and GPX only if the coordinates may be kept), keep raw files and the field sheet together, do not commit
IQ recordings or private coordinates to git.
