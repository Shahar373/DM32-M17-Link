# Operator evidence form: Raspberry Pi integration session

Fill this in **by hand**, in the archive that `collect-evidence.sh` produced (`EVIDENCE.md`). A row becomes
`PI_VERIFIED` or `HARDWARE_VERIFIED` in [HARDWARE_VALIDATION_MATRIX.md](HARDWARE_VALIDATION_MATRIX.md) only with
what you record here.

The honest answers are `PASS`, `FAIL` and `NOT DONE`. `NOT DONE` is always acceptable.

## Attach the lab evidence first

The operator's 2026-12-17 results (LAB-1…LAB-5 in the matrix) are recorded as reported. To make them evidence, add to
this archive: the lab scripts or a description of them, the logs, the 10 decoded messages, the RX and TX frequency
corrections used, the rx gain and mode, the TX attenuation and the load. They are compared with the gateway's values in
[LAB_PATH_INTEGRATION §3](../integration/LAB_PATH_INTEGRATION.md). Redact secrets (the Telegram token) first.

## Rules (repeat them before each session)

- You perform every step yourself. The gateway never starts a step on its own.
- **No transmission** unless the step says TX:
  - TX steps need your own decision, your callsign, the lowest power and a 50 Ω dummy load (or a licensed test
    setup);
  - you set `tx_enabled = true` and arm TX by hand.
- **No autonomous session on a physical radio.** The gateway refuses it in code (`physical_autonomy_not_authorized`).
  Do not try to work around this.
- Do not copy another unit's frequency correction (+3600 Hz was one lab Pluto).

## Session

| Field | Value |
|---|---|
| Date and time | |
| Operator / callsign | |
| Raspberry Pi model, OS (`release.txt`) | |
| Gateway release (`release.txt`) | |
| m17link_sdr version, ModemReceiver yes/no, copies (must be 1) | |
| Radio / SDR units and serials | |
| Antenna / dummy load / attenuators | |
| Frequency used | |

## Pi platform

| ID | Step | Result | Evidence file / note |
|---|---|---|---|
| PI-1 | `inspect.sh`, `check-deps.sh` | | `inspect.txt` |
| PI-2 | `install.sh` self-test prints `m17link_sdr ... from .../vendor` and one copy | | install log |
| PI-3 | `kill -9` of the service → systemd restarts it, nothing sent, queued items held | | `journal.txt` |
| PI-5 | soak hours with the simulator: RSS start/end, temperature, `get_throttled` | | `status.json`, `release.txt` |
| AU-P | Radio → Autonomous session shows "physical_autonomy_not_authorized" with a physical backend | | `autonomy.json` |

## oldsdr laboratory profile (opt-in; see [RX_ONLY_CHECKLIST](RX_ONLY_CHECKLIST.md))

| ID | Step | Result | Evidence |
|---|---|---|---|
| OS-1 | profile `profiles/oldsdr-lab.toml` installed; `check-config` OK; `tx_enabled = false`, `autonomy.enabled = false`, `telegram.mode = mock` | | `check-config.txt` |
| OS-2 | `receiver.json`: requested `modem`, active `modem`, fallbacks 0 | | `receiver.json` |
| OS-3 | idle channel for 60 s reads `IDLE` (no false busy); `afc.noise_floor_dbfs` stable | | `receiver.json` x3 |
| OS-4 | DM32 messages decoded by the gateway: ___ of 10 (compare LAB-3: 10 of 10) | | table |
| OS-5 | the lab bridge was stopped before the gateway started (one owner of the Pluto) | | note |

## Half-duplex timing (after PL-15/PL-16; see [HALF_DUPLEX_TIMING](../integration/HALF_DUPLEX_TIMING.md))

| ID | Step | Result | Evidence |
|---|---|---|---|
| TM-1 | `timing.json` saved after at least 20 cycles; `summary` has mean and max for every phase | | `timing.json` |
| TM-2 | per cycle: did the DM32 decode the gateway's burst? (needed to judge any delay change) | | table of 20 |
| TM-3 | any delay you changed: old value, new value, both summaries, both decode counts (one change at a time) | | note |

## Pluto, receive only (`tx_enabled = false`)

| ID | Step | Result | Evidence |
|---|---|---|---|
| PL-1 | the radio opens, `health.state = connected`, `tx_check.reason = tx_disabled` | | `radio.json` |
| PL-2 | SMS from a DM32 received once, text exact | | screenshot / `radio.json` |
| PL-7 | `health.modem.carrier_offset_hz` vs an external measurement (G2: the full offset, not the residual) | | numbers |
| PL-10 | `health.modem.receiver_selection` shows `requested` and `active` (default `baseline`; `modem` only when opted in) and `fallbacks` = 0 | | `radio.json` |
| PL-11 | G1: channel state turns `busy` while a DM32 transmits nearby, `IDLE` after; `channel_unknown` while the Pluto is unplugged | | `radio.json` before/during/after |
| PL-12 | G6: RF bandwidth as configured (default 200 kHz); SDR-PL-04 filter-floor results at 200, 250 and 400 kHz attached | | note |
| PL-9 | refused while `m17link_sdr` holds the same Pluto (device lock) | | `status.json` |
| PL-14 | the **gateway** (not the lab script) receives the same DM32 Hebrew messages as LAB-1, text exact, 10 of 10 | | `radio.json`, messages, the correction value used |

## Pluto, transmit (dummy load, your decision)

| ID | Step | Result | Evidence |
|---|---|---|---|
| PL-3 | one SMS into the dummy load at −30 dB; spectrum with the RSP1B (G5: no key clicks at the burst edges) | | screenshot |
| PL-6 | LO leakage between bursts | | screenshot |
| PL-4 | a DM32 receives the gateway's SMS | | photo of the DM32 |
| PL-15 | one SMS sent by the **gateway** (armed, then disarmed), the DM32 shows it; compare with LAB-2 | | arm record, TX log, photo |
| PL-16 | half-duplex switching through the gateway: 20 cycles receive, transmit, receive; no self-decode, no stuck TX, receiver recovers (this is not a soak; do not call it continuous) | | `blanked_samples`, `rx_invalid`, TX count, channel state per cycle |

## DM32 on the programming cable (firmware session checks H1–H6, PR #26)

Use a TX/RX/GND-only adapter if you have one. Your hand is ready to remove the cable or the battery at any time.

| ID | Step | Result | Evidence |
|---|---|---|---|
| DM-1 / H1 | open and close the port: the radio never keys | | note |
| H2 | GET_INFO / GET_STATUS answers (`radio.json` → `health.radio`) | | `radio.json` |
| H3 | **latch test**: a second radio transmits a voice call to the DM32 while the gateway runs. Record `health.line.wire.counters.writes_while_radio_sending` (expected 0) and whether the DM32 ever keys or latches | | `radio.json` during and after |
| H4 | F1 firmware only: channel state follows a call (`M17_CALL` / `IDLE`). RC1: `channel_unknown`, and the gateway refuses to transmit (G1) | | `radio.json` |
| H5 | arm request → keypad "Host TX?" → SMS → second radio receives | | photo |
| H6 | session lapse: no host traffic for 30 s during a long call (the gateway stays silent while the radio sends) | | `journal.txt` |

## Notes

Write here anything unexpected, with the time. Attach photos and screenshots to the archive.
