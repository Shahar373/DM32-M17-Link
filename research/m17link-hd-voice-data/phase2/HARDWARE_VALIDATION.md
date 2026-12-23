<!-- SPDX-License-Identifier: MIT -->
# Supervised hardware validation: prepared, not started

**Status: NOT APPROVED, NOT RUN.** Every step needs the owner present. This branch stops here.

## Needed first

| # | Gate | State |
|---|---|---|
| G1 | The owner approves flashing a research image on the one DM-32UV | open |
| G2 | Recovery tested and a full backup made ([RECOVERY](../../../docs/hardware/RECOVERY.md), [READINESS_KIT](../../../docs/hardware/READINESS_KIT.md)) | open |
| G3 | Codec licence and patent review | open |
| G4 | Images rebuilt from the approved commit, SHA-256 written down | open |
| G5 | For stage C only: a conducted source of HD signals | **does not exist** |

**About G5.** Nothing in this project transmits HD, on purpose, and the RSP1B only receives. Stage C needs a signal generator that plays IQ files into a cable with
attenuators, with its own approval. It must not be replaced by adding a transmit path.

## Stage A: no signal (`m17link-hd-bench`)

Antenna connector on a dummy load. Stop at the first failure.

| # | Do | Pass |
|---|---|---|
| A1 | Start; `version`, `tasks` | starts, no watchdog reset, version as built |
| A2 | Press PTT on FM, DMR and M17 channels, spectrum watched by the RSP1B | refused, no carrier |
| A3 | `m17 bench`, then `view m17_rx` | `hdb.done=1`, `bits_crc=4c7d356d`, `pcm_crc=7e1e75e5`, `vit_ok=1` |
| A4 | Work out times: cycles ÷ `hdb.cpms` | decoder maximum under 10 ms per 20 ms; Viterbi maximum under 10 ms |
| A5 | `hdb.stack` and the `tasks` stack marks | no task under its floor in `firmware/stack_floors.json` |
| A6 | One hour idle on an M17 channel | no reset, no HD call, `hd.calls=0` |

## Stage B: standard M17 still works (`m17link-hd-rx`)

Uses an already approved M17 signal source, conducted. Compare with `m17link-hd-ref`, the same image without HD.

| # | Do | Pass |
|---|---|---|
| B1 | 20 voice calls and 20 packets at a strong level | all received by both images |
| B2 | The same near the threshold | HD image within 2 % of the reference |
| B3 | FM and DMR reception | as the reference image |
| B4 | `view m17_rx` after it | `hd.calls=0`, `hd.frames=0` |

## Stage C: HD reception (needs G5)

| # | Do | Pass |
|---|---|---|
| C1 | One 10 s HD call, strong | callsign right, speech clear, `hd.bad=0`, `hd.last_n` as sent |
| C2 | `hd.*_us`, `hd.frm_late`, `hd.dec_late`, `hd.underruns` | no late frame, decode or underrun |
| C3 | Join in the middle | heard after about 400 ms, silent before |
| C4 | M17, HD, M17, packet, HD in a row | all received, no noise between |
| C5 | Level steps down to the threshold; the same cable into the RSP1B and `hdsdr` | curve recorded; the RSP1B is not calibrated, so relative levels only |
| C6 | A standard M17 receiver on the HD signal | stays silent |

## Afterwards

Flash the previous image again and confirm its SHA-256 and settings. File the raw debug-link output with the results, labelled HARDWARE. Until then every HD claim stays
BUILD, HOST or SIMULATION.
