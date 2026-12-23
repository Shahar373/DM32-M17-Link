<!-- SPDX-License-Identifier: MIT -->
# Stored voice messages on the handheld

**Verdict: NO-GO for now.** Nothing was implemented. This is about recording, keeping and replaying voice *on the radio*. Voice messages between computers work in the prototype (SIMULATION).
[Text and position](HANDHELD_TEXT_POSITION.md) do not depend on anything here.

## Why

| Length | IMBE 4400 | Opus 8k |
|---|---:|---:|
| 5 s | 2.8 kB | 5 kB |
| 10 s | 5.5 kB | 10 kB |
| 30 s | 16.5 kB | 30 kB |

1. **RAM.** FP2.1 has 32 kB free. One 30 s IMBE message would take half and would be gone at power-off.
2. **Flash.** The radio has 16 MB of data flash, but **no byte of it is confirmed free** ([audit](../phase18b/RESERVED_SPACE_AUDIT.md)). Areas that look empty belong to the codeplug, the calibration, the ID database
   or future upstream use. Writing there could damage settings that cannot be restored.
3. **Codec.** Opus does not fit the radio at all. IMBE fits by [calculation](../../research/m17link-hd-voice-data/RESOURCE_BUDGET.md), but its legal position is open. Codec2 is already in the firmware
   and [needs less](../phase22a/VOICE_RECORDING_FEASIBILITY.md): 4 kB for 10 s.
4. An earlier RAM-only store (`m17l_vmsg`) was withdrawn for the same reasons.

## What would change the verdict

| Needed | Who |
|---|---|
| A flash area given to applications, in writing, with the upper limit of the ID database lowered to match | RadioFoundry |
| A tested wear, power-loss and restore procedure on a backed-up radio | operator, separate approval |
| Decision on whether a private recording may stay on a radio that can be lost, and how it is erased | product owner |
| IMBE legal review, or the choice of Codec2 | legal review |

**Cheaper alternative:** the radio stays a modem or an ordinary M17 radio, and the Gateway stores the voice.
