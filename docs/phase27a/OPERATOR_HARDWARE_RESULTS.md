# RC1 on the radio: operator-reported hardware results (2026-12-17)

**Evidence class: HARDWARE, operator-reported.** The operator ran these tests on their own equipment and reported
the outcome. No log, capture, measurement or hash from these sessions is in this repository. Raw material stays
private with the operator. The lab scripts named below live only on the operator's Windows PC (`C:\m17link\pluto-lab`)
and are not part of this repository. Nothing here was run, observed or checked by an automated session.

## Equipment

- Baofeng DM-32UV running **M17Link Preview 1 RC1** (`m17link-preview`, source `1579c0e`, image SHA-256
  `9cccd8fc258a3dd593c1e77bd26a05cb69f8f826c83e46997418b38b6339cd6e`, 697,356 B, per
  [final_build_1579c0ed48ab.json](data/final_build_1579c0ed48ab.json)). The operator installed it. The installed
  image's hash, the codec-merged file and the program-flash read-back were not supplied to this repository.
- SDRplay **RSP1B** as the gateway receiver.
- **ADALM-PLUTO** as the gateway transmitter.
- A Windows PC running the operator's Python gateway scripts (`telegram_to_m17.py`, `telegram_rc1_once.py`).
- The Telegram Bot API, with the operator's own bot and chat. No credentials or identifiers are recorded here.

## Results

| # | Test | Path | Result (operator) |
|---|---|---|---|
| R-1 | RC1 install and boot | install by the operator; boots and operates | **PASS** |
| A | DM32 → Telegram | DM32 M17 packet → RSP1B → Python M17 decoder → Bot API → Telegram client. Hebrew text "הכול תקין"; forwarding counter `forwarded=1` | **PASS** |
| B | Pluto → DM32 | Python M17 encoder → Pluto → DM32. Text `HELLO FROM PLUTO` | **PASS** |
| C | Telegram → DM32 | Telegram client → Bot API → Python gateway → M17 packet encoder → Pluto → DM32. Hebrew text "שלום מהטלגרם"; the real-time workflow also demonstrated | **PASS** |
| BUG | Hebrew text in a message notification | shown as placeholder characters; correct in M17 → Messages. Corrected 2026-12-17: the notification belongs to the DMR messaging interface (RadioFoundry's shared inbox), not to M17Link | **BUG**, [KI-14](HEBREW_NOTIFICATION_BUG.md) |

**Pluto frequency correction.** The Pluto transmitted on frequency with a correction of **+3600 Hz** in this
experiment. This belongs to that Pluto unit's reference oscillator on that day. It is not a protocol value or a
project default. Every Pluto, and every temperature, needs its own correction, measured against a known reference.

## What these results establish

- RC1 installs and boots on this DM-32UV.
- The radio transmits M17 packet messages that an RSP1B and the Python decoder receive.
- The radio receives M17 packet messages from a Pluto-based transmitter.
- Hebrew content survives both directions, and the M17 inbox shows it correctly.
- There is one Telegram-to-radio delivery and one radio-to-Telegram delivery, each through a gateway on a Windows PC.
- Bidirectional messaging works as a **proof of concept**.

## What they do not establish

- Continuous unattended gateway operation.
- Receiving and transmitting at the same time in one gateway process.
- Reliability over hours or days, or a delivery rate.
- Delivery acknowledgements, retries, duplicate suppression.
- More than one radio.
- A Raspberry Pi deployment.
- Range, weak-signal or field performance.
- Encryption. None exists, by design.
- Voice. Not part of these tests.
- That the image on the radio is byte-identical to `9cccd8fc…`. This needs the read-back comparison
  (`5_CHECK_READBACK_FILE.bat` in the [offline preflight kit](OFFLINE_PREFLIGHT_KIT.md)). Until then the identity
  rests on the operator's statement.
- Any individual preflight check (stage B of the kit) on the real backups. Those stay **PENDING** until the operator
  runs them.

## Phase 12.1 compared

Phase 12.1 proved DM32 → Telegram with the integration image via an RSP1A, 2 of 2 broadcast messages
([VALIDATION_AND_NEXT_HE.md](../phase12/VALIDATION_AND_NEXT_HE.md)). RC1 adds the opposite direction through a
Pluto, a full Telegram → radio path, and the RSP1B.

## Single-Pluto half-duplex laboratory bridge on a Raspberry Pi 5 (operator-reported, 2026-12-17)

**Classification: HARDWARE_VERIFIED, short supervised laboratory half-duplex demonstration, operator-reported.**
It applies to the operator's **independent laboratory bridge script**, not to the production Gateway (`gateway/`) and
not to `sdr/`. As above, no log, capture or measurement from the session is in this repository, and nothing here was
run or observed by an automated session.

### Configuration

- Raspberry Pi 5 (4 GB), Debian 13 ARM64, hostname `oldsdr`. No Windows computer in the communications path.
- One **ADALM-PLUTO Rev.C** for both receive and transmit (`pyadi-iio` 0.0.17).
- DM32-UV running RC1. Real Telegram Bot API (operator's own bot).

| Parameter | Value |
|---|---|
| Channel | 431,850,000 Hz |
| RX sample rate / TX sample rate | 1,000,000 / 1,200,000 |
| RX LO offset | -50,000 Hz |
| TX frequency correction | +3,600 Hz (that Pluto unit's oscillator, see above; not a protocol value) |
| RF bandwidth | 200,000 Hz |
| RX gain | manual, 40 dB |
| AFC | enabled |
| Noise reference | local, 18 to 35 kHz |
| Listen Before Talk | enabled |

### Results (operator)

| Item | Result |
|---|---|
| Real DM32 messages decoded | 4 |
| Telegram API deliveries accepted | 4 |
| Telegram-originated messages received and encoded | 3 |
| Physical TX submissions completed | 3 |
| Automatic returns to RX | 3 of 3 |
| Real radio reception after every TX | yes |
| Queue expiration, persistent busy-channel lock, process restart, manual intervention between messages | none |
| TX cycle (the TX function only) | 1,669 / 1,654 / 1,684 ms, mean 1,669 ms |

The TX figures cover the TX function, **not** the complete end-to-end RX recovery interval.

### Finding

The combination of a **local noise-floor estimate** and **manual RX gain** resolved the previously seen persistent
busy-channel behavior in this short experiment. The earlier AGC hypothesis remains **under investigation**: this run
does not confirm or exclude it.

### Not claimed

Long-term reliability, delivery acknowledgements (none were exercised), production readiness, a Gateway result,
full-duplex operation (out of scope), range or field performance, the number of runs beyond the counts above.

### Selected architecture (unchanged)

Single-frequency half-duplex, Listen Before Talk, addressed delivery acknowledgements, bounded retries, duplicate
suppression. Full-duplex development is out of scope.

### Consequence for the firmware work

None for RC1/RC2: this concerns the SDR side. It does support the position-report rules (the radio never reports
into a busy channel; see [HANDHELD_GPS_REPORTING.md](../post-rc1/HANDHELD_GPS_REPORTING.md)) only as a design
parallel, not as evidence.
