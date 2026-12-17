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
