<!-- SPDX-License-Identifier: MIT -->
# HDRAW version 1: raw frames between a computer and a radio

**PROPOSED. No firmware implements it.** Reference: `hddata/m17link_hd/rawif.py` (`RawHost` is the computer, `SimRadio` is the behaviour asked of a radio),
tested in `tests/hddata/test_rawif.py`. Golden messages are in `hddata/vectors/hddata_v1.json`.

The radio modulates, demodulates and finds sync words. Coding, repeats and storage stay on the computer, so the protocol can change without new firmware.

## Transport

Existing KISS framing on the existing serial port, data frames on **port 3**, which M17 KISS v0.1 leaves unused. Each payload is `op, body, CRC-16`: the CRC (as in M17) covers op and body, because KISS has none. A
message with a wrong CRC is dropped and counted. A firmware that offers this should say so with a new GET_INFO capability bit; bit 16 is suggested, **not allocated**.

| Op | Direction | Body |
|---|---|---|
| 01 HELLO | → radio | version |
| 81 HELLO_REPLY | ← | version, flags (1 simulated, 2 can transmit, 4 armed), most frames per burst (90), soft bits (4) |
| 02 TX_BEGIN | → | burst id u16, frames u8, CRC-32 over all frame bytes, valid for ms u16 |
| 03 TX_DATA | → | burst id, first index u8, then n × (kind u8, 46 coded bytes), n ≤ 20 |
| 04 TX_COMMIT | → | burst id |
| 05 TX_ABORT | → | burst id |
| 90 TX_STATE | ← | burst id, state, reason, radio ms u32 |
| 06 RX_ENABLE | → | 0 or 1 |
| 91 RX_FRAME | ← | reception id u16, sequence u8, kind u8, radio ms u32, quality u8, 184 bytes soft values |
| 92 RX_END | ← | reception id, frames u8, radio ms u32 |

Frame kinds: 1 header, 2 data. TX states: 1 accepted, 2 on air, 3 done, 4 refused, 5 aborted, 6 expired. Reasons: 1 radio busy, 2 channel busy, 3 not armed, 4 burst damaged, 5 too long,
6 no transmitter in this firmware, 7 the operator took over.

## Rules for the radio

1. **It keys only after COMMIT, and only if every byte arrived** and the CRC-32 fits. A slow or broken serial link can never leave a half burst or a stuck transmitter on air.
2. A burst that did not start before its time limit is dropped as *expired*. Nothing is sent late.
3. The channel, the arming state and the time limit are checked again immediately before keying.
4. One burst buffer. While a committed burst waits or is on air, another is refused.
5. The operator's PTT, disarming, the time-out timer or a lost host session ends a burst at once.
6. Preamble, header order, end words and padding come from [PROTOCOL](PROTOCOL.md). The radio checks lengths, not contents.
7. Every accepted burst ends in exactly one of done, refused, aborted, expired.

Arming must use the firmware's **existing** arm request and its limits. HDRAW adds no second way to transmit.

## Soft values

368 per frame, 4-bit two's complement, −7 to 7, the first in the high half; positive means bit 0, 0 means no information. **Scaling: 7 = 0.5 × the mean magnitude of the frame**, larger values
clipped. [Measured](COMPARISON.md#a-receiver-improvement-found-on-the-way) on synthetic signals, this is better than unlimited values.

## Load

| | |
|---|---|
| One received frame on the wire | about 200 bytes every 40 ms = 5 kB/s of the 11.5 kB/s that 115,200 baud carries |
| Upload of a full burst | 4.2 kB, about 0.37 s |
| Radio memory | one burst: 90 × 47 = 4,230 bytes, plus receive queue. **Not in any memory budget yet** |

These are calculated. The DM32's serial line also carries PTT ([hardware profile](../hardware/HARDWARE_PROFILE.md)), so stage H2 of the [roadmap](INTEGRATION_ROADMAP.md) has to measure it.

## The transmit lock

`RawHost.transmit` raises `TransmitDisabled` unless the transport object **and** the radio's HELLO both say *simulated*. `HOST_RADIO_TX_ENABLED` is a constant in the source; no
setting, environment variable or API reaches it. The package contains no serial transport at all.
