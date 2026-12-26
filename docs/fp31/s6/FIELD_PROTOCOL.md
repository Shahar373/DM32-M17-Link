<!-- SPDX-License-Identifier: MIT -->
# Field experiment protocol

Status: **not yet run**. No distance has been measured. Simulation results say nothing about range.

The operator carries out every transmission. No software here keys a radio. Transmit only with a valid amateur licence,
on a frequency and power you may use, identify as required, and check the rules on encryption and message content.
The person at the mobile end does not operate screens while driving.

## Voice baselines

| Role | Codec | `mode` | What it is |
|---|---|---|---|
| Primary reference | IMBE 4400 | `hd_live` | the owner's working voice mode on both radios (owner-reported) |
| Compare | Codec2 3200 | `m17_3200` | M17 voice |
| Compare | Codec2 1600 | `m17_1600` | M17 voice |

MBE 2400, Robust Data and Adaptive Link are research candidates. **No radio has them**, and the plan has no run for
them. When one exists on both radios, add it to `fieldplan.BASELINES` and run it in the same campaign.

The two directions (A→B, B→A) are always planned, counted and reported separately.

## Set-up

- **A:** mobile DM-32UV. **B:** fixed DM-32UV, with the Raspberry Pi 5 gateway (`with_pi`) or alone (`without_pi`).
- RSP1B: optional independent receiver at a fixed, recorded place. Never connected to a transmitter output.
- Record in the experiment: both device ids and firmware SHA-256, mode, frequency, power **setting**, antennas,
  installation (mount, height, orientation, cable), surroundings, weather.
- Clocks: compare every logging device with one reference (GPS time) before and after. Enter the difference as
  `clock_offset_s`. Set the radios' clocks if their logs will be used.
- Choose the `speed_profile` for the leg (`walking`, `urban`, `highway`): it bounds how far the radio can have moved
  between a fix and a measurement.
- Position: the mobile end should log a fix every 1–5 s. With one report a minute at road speed, most measurements
  come out **unlocated**, by design.
- Install the offline map package, run "check package", and confirm it covers the route at the zooms you need.
- Do one dry run at under 100 m: all logs appear and reconcile.

## Position confidence

| Class | Meaning |
|---|---|
| observed | a fix within 2 s |
| interpolated | between two valid fixes at most 120 s apart |
| estimated | one nearby fix held, at most 120 s |
| unlocated | no fix, or the uncertainty would pass the limit (default 250 m on the map, selectable from 50 m) |

The uncertainty is a bound under stated assumptions (fix accuracy, speed bound, clock agreement), not a standard
deviation. A fix without its own fix time is not used. For a checkpoint claim use a limit of 100 m or less.

## Logs

The handheld is **not** assumed to keep any log. Sources, any of which may be absent:

1. the gateway recorder (end B, when `with_pi`);
2. the field sheet, one per operator, imported on the report tab (CSV);
3. records from other tools as `m17link.lab.record` JSON;
4. the optional SDR.

Field sheet columns: `utc,observer,direction,traffic,event,seq,id,mode,words_correct,words_total,note`.

- `utc` with a time zone (`2027-01-10T10:00:05Z`). `event`: `log_start`, `sent`, `heard`, `not_heard`, `acked`,
  `log_stop`. `mode`: `imbe`, `c2_3200`, `c2_1600`.
- **Counter fallback:** the talker numbers every transmission (`seq`, starting at 1 per run) and says the number first.
  Sending only a `sent` row per number and a `heard` row per number received is enough.
- `log_start`/`log_stop` for an observer mean "I wrote down everything between these". Only then does silence count as
  not received. A radio restart or a break in attention: write `log_start` again without a stop.

Outcomes per transmission: **received**, **not received** (log complete, or `not_heard`), **unknown** (everything
else). Unknown is never counted either way. A rate uses only transmissions declared as sent. An SDR reception is not
delivery.

## Runs

Nominal checkpoints: 1, 3, 5, 10, 15 and 20 km; extend to 25 and 30 km only if 20 km still passes. Record the actual
distance from both positions. For each configuration drive out through the checkpoints, then back.

At each stop, stationary, engine state noted:

1. Marker `checkpoint <km> km voice=<sent> position=<sent>`, totals for **both directions together**.
2. **Voice:** per baseline and direction, 20 transmissions of one word each from `fieldplan.word_list(words_seed)`.
   The listener has no list and writes what was heard. Enter `words_correct`/`words_total`. The order of the baselines
   rotates from stop to stop.
3. **Data:** per direction, 20 uniquely numbered messages and 20 position reports.
4. **Loss and recovery** (first checkpoint with losses, and one farther): move behind an obstruction, send until a
   failure, return, send every 10 s until success. Five cycles.

[examples/field-plan.csv](examples/field-plan.csv) lists all 192 runs (144 voice, 48 data). That is several days of
work: a first pass with `without_pi` omitted, or with IMBE only at the near checkpoints, is a legitimate reduced plan
and must be reported as reduced.

## What counts

| Result | Criterion at a checkpoint |
|---|---|
| Voice | lower 95 % bound of frame delivery ≥ 80 %, at least 20 transmissions ("not met" from 5, when even the upper bound is below), sent count declared; word score beside it |
| Text | lower bound of acknowledged ≥ 80 %, at least 20 unique messages |
| Position | lower bound of valid positions received / sent ≥ 80 %, at least 20 |
| Recovery | 95th percentile ≤ 30 s, at least 5 cycles |

A checkpoint declared in a marker is a result even when nothing was received there (0 of n). Two legs to one checkpoint
add up. A range stops at the first checkpoint that is not met, including one with too few samples. While any declared
transmission is unknown the report gives no delivery rate, only the bounds.

With 20 text messages 20/20 gives a lower bound of 84 % (20 whole voice calls: 82 %); 19/20 gives 76 % and is shown as **too few**, not as a failure.

A limit is reported per direction-pooled checkpoint, with counts, intervals, antennas, terrain and date. If no
checkpoint beyond the last passing one failed, the report says the boundary was **not found**: it is not a maximum
range. Human intelligibility is reported only where a listener scored words.

Where the radio gives no frame counts, voice range rests on the word score and the SDR, and the frame criterion is
reported as unavailable. The gateway does record the receiver's frame counts of received calls when they are valid.

## After the day

Download the printable report, export CSV (and GPX only if the coordinates may be kept), keep raw files and field
sheets together, do not commit IQ recordings or private coordinates to git.
