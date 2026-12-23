<!-- SPDX-License-Identifier: MIT -->
# Hardware validation: two DM-32UV and an RSP1B

**NOT APPROVED, NOT RUN.** The owner is present at every step and approves each stage separately. Stop at the first failure. It replaces nothing: it extends the
[HD LIVE checklist](../../research/m17link-hd-voice-data/phase2/HARDWARE_VALIDATION.md) for the integrated image.

## Before anything

| # | Gate |
|---|---|
| G1 | The owner approves flashing `m17link-fp3-hd-lab-ref` and `m17link-fp3-hd-lab` on radio **A**. Radio **B** keeps its approved firmware |
| G2 | Recovery tried on radio A, full backup made ([RECOVERY](../hardware/RECOVERY.md), [READINESS_KIT](../hardware/READINESS_KIT.md)) |
| G3 | IMBE review allows the test |
| G4 | Images built twice from the approved commit; the SHA-256 are equal and written down |
| G5 | Dummy loads on both radios, 60 dB or more of attenuation between B and A or the RSP1B, checked **before** B transmits. The RSP1B is damaged by a direct connection |
| G6 | For stage C: a signal generator that plays IQ files into the cable, with its own approval. **It does not exist yet.** The laboratory image cannot replace it: it does not transmit |

**Roles.** A: device under test, receives. B: sends standard M17 only, with approved firmware. RSP1B: watches and records; it cannot transmit.

## Stage A: radio A alone, dummy load, no signal

| # | Do | Pass |
|---|---|---|
| A1 | Start both images; version, home screen, menus in English and Hebrew | no reset; the choice is "Standard M17" |
| A2 | PTT on FM, DMR and M17; send a message; ask for a transmission over KISS port 1 and port 3. The RSP1B watches 430 to 440 MHz | everything refused, **no carrier** |
| A3 | M17 menu > HD reception > self-test, three times | passes; `hdt.crc=4c7d356d,7e1e75e5` |
| A4 | `view m17_rx`: `hdt.enc_us`, `hdt.dec_us`, `hdt.voice_us`, `hdt.data_us` | longest encoder and decoder step under 10 ms, longest frame under 10 ms. Compare with [RESOURCES.md](RESOURCES.md) |
| A5 | `tasks` after A3 and after stage C | no task under its floor in `firmware/stack_floors.json` |
| A6 | Modem SRAM: read settings, read the codeplug by CPS, scan contacts and read the log, each during DMR reception and M17 reception, for 30 minutes | checksums and CPS image equal to those made with the radio idle; no reset. **If not: R4** |
| A7 | One hour on an empty M17 channel with voice and data on | no reset, no call, no object |

## Stage B: standard M17 from radio B, cabled

| # | Do | Pass |
|---|---|---|
| B1 | 20 voice calls and 20 packets, strong, with the ref image and with the lab image in each of its three modes | all received |
| B2 | The same at the level where the ref image loses 5 % | the lab image within 2 percentage points |
| B3 | FM and DMR reception | as the ref image |
| B4 | HD counters after it | no call, no object |
| B5 | B detuned by 0, ±600, ±1000 and ±1200 Hz, measured with the RSP1B | matches [the ±1000 Hz study](MODEM_OFFSET_1000HZ.md); decides whether a correction is needed |

## Stage C: HD reception (needs G6)

| # | Do | Pass |
|---|---|---|
| C1 | One 10 s HD call, strong | right callsign, clear speech, `hd.bad=0`, no late frame or underrun |
| C2 | HD DATA at each rate, strong: text, Hebrew text, position, telemetry | in the messenger once each, correct |
| C3 | Level down in 1 dB steps; the same cable feeds the RSP1B and `m17link_sdr --hd` | both curves recorded; the radio within 2 dB of [the simulation](data/hd_data_firmware.json). Levels are relative |
| C1b | End 20 HD calls with the signal removed; read the modem's dropped-block counters before and after | no block dropped (known issue K8) |
| C4 | M17, HD voice, data, packet, voice in a row; change the channel in the middle | everything received, no noise between |
| C5 | A file cut off at half, sent again within 120 s | finished by the second attempt on the computer |
| C6 | Radio A on the Gateway (`source = "dm32"`, Telegram off) while it receives 30 long objects | no gap in the raw numbers; M17 events still arrive |
| C7 | HD signals into radio B with standard firmware | B stays silent |

## Afterwards

Flash radio A's previous image, compare its SHA-256 and settings with the backup. File the raw logs with the results, labelled HARDWARE. Only then change a row in [ACCEPTANCE.md](ACCEPTANCE.md).
