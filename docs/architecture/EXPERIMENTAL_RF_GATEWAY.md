# Experimental over-the-air Telegram gateway (operator lab, 2026-12)

Status: **EXPERIMENTAL.** The operator ran this gateway on their own Windows PC with their own scripts.
It is not in this repository. Results are in [OPERATOR_HARDWARE_RESULTS.md](../phase27a/OPERATOR_HARDWARE_RESULTS.md)
(operator-reported, one delivery each way). This page records the shape so that the planned gateway work starts from
what worked. It is not a design that has been approved for unattended use.

## 1. How it differs from the Phase 12 Pi design

[RASPBERRY_PI_GATEWAY.md](RASPBERRY_PI_GATEWAY.md) and `gateway/` connect the radio to the host with a cable (USB CDC,
KISS). The radio then transmits for the host. The lab gateway has no cable to the radio. It is a separate RF station
that talks to the DM32 over the air:

```
                 ┌──────────── separate RF station (Windows PC) ────────────┐
DM32 (RC1) ─RF─► RSP1B ─IQ─► M17 demod/decoder ─► text ─► Telegram adapter ─┼─► Bot API ─► Telegram
DM32 (RC1) ◄─RF─ Pluto ◄─IQ─ M17 modulator     ◄─ packet ◄─ Telegram adapter ◄┼── Bot API ◄─ Telegram
                 └──────────────────────────────────────────────────────────┘
```

The radio runs stock RC1, so it needs no firmware change and no host link. The station is a second transmitter with
its own callsign and its own licence responsibility. The radio's TX permission and arming rules do not cover it.

## 2. Layers

| Layer | Lab (operator) | In this repository today | Gap |
|---|---|---|---|
| L0 Radio firmware | RC1, unchanged | `firmware/` overlay, RC1 frozen at `1579c0e` | KI-14 notification bug only |
| L1 RF front end | RSP1B (RX), Pluto (TX, +3600 Hz correction on that unit) | `sdr/m17link_sdr/sources.py` (SDRconnect, recorded and synthetic sources; RX only) | no TX path; correction is per unit |
| L2 M17 modem | operator's Python encoder/decoder | `sdr/m17link_sdr/decoder.py` (RX, via the native core); `core/` encoder | no packaged TX modem |
| L3 Message transport | M17 packet mode, one text per frame | `host/sdk/python/m17link/` messenger | no ack, no retry, no message id on the radio path |
| L4 Bridge / policy | scripts `telegram_to_m17.py`, `telegram_rc1_once.py` | `sdr/m17link_sdr/telegram.py` (RX → Telegram notifier), `gateway/telegram.py` (mock-tested) | no allow-list or rate limit in the lab; no TX queue |
| L5 Telegram | Bot API, operator's bot | `MockTelegramApi` / `MockBotApi` in tests | credentials stay out of the repo |

The layers keep these interfaces:
- L1 ↔ L2: complex baseband samples at a fixed rate.
- L2 ↔ L3: M17 frames (LSF + packet payload, CRC checked).
- L3 ↔ L4: `(src, dst, text, id?)`.
- L4 ↔ L5: Telegram updates and messages.

With these interfaces each layer can be tested on its own with the synthetic source and mocks.

## 3. Rules the lab gateway must meet before it runs unattended

These come from the Phase 12 design. They also apply over the air:

- Every transmission carries the station's own callsign. The Telegram sender goes inside the text.
- An allow-list covers Telegram users and callsigns in both directions.
- A rate limit applies per user and per hour, with a maximum TX time per message.
- No content is marked or sent encrypted.
- Messages queue while the transmitter is off. Nothing is sent automatically after a restart. An interrupted
  message is not resent automatically.
- Tokens are kept in a file readable only by the service user, never in the repository.
- Unattended third-party traffic is a regulatory decision for the licence holder before any build.

## 4. Known engineering points

- **Frequency correction.** The Pluto needed +3600 Hz. A fixed constant will drift with temperature. The service should
  take the correction from configuration per device, and ideally measure it against a received DM32 transmission
  with the RSP1B.
- **Half duplex.** The tests ran RX and TX separately. A service must stop or blank RX while the Pluto transmits,
  or the receiver hears the station's own signal.
- **One delivery each way.** Neither throughput nor loss rate is known.
