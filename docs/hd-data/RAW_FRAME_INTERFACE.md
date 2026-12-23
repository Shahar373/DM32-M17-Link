<!-- SPDX-License-Identifier: MIT -->
# HDRAW version 1: raw frames between a computer and a radio

**The receiving half is implemented in the laboratory image `m17link-fp3-hd-lab` ([HD_LAB](../fp3/HD_LAB.md); SIMULATION, never run on a radio). The sending half is PROPOSED and only simulated.**
**The sending half as the RC1 candidate `m17link-fp3-full` implements it, and all additions since: [HOST_CONTRACT](../fp3/HOST_CONTRACT.md), which wins where the two pages differ.** The laboratory image answers TX_BEGIN, TX_DATA and TX_COMMIT with state 4 (refused), reason 6 (disabled in this build). Reference: `hddata/m17link_hd/rawif.py` (`RawReceiver` and `RawHost`
are the computer, `SimRadio` is the behaviour asked of a full radio) and `sim.ListenRadio` (a radio that only receives), tested in `tests/hddata/test_rawif.py` and `test_rxsession.py`. Golden messages are in `hddata/vectors/hddata_v1.json`.

The radio modulates, demodulates and finds sync words. Coding, repeats and storage stay on the computer, so the protocol can change without new firmware.

## Transport

Existing KISS framing on the existing serial port, data frames on **port 3**, which M17 KISS v0.1 leaves unused. Each payload is `op, body, CRC-16`: the CRC (as in M17) covers op and body, because KISS has none. A
message with a wrong CRC is dropped and counted. The laboratory image says so with GET_INFO capability bit 16 (`M17L_CAP_HDRAW`), which is **not agreed with anybody yet**.

| Op | Direction | Body |
|---|---|---|
| 01 HELLO | → radio | version |
| 81 HELLO_REPLY | ← | version, flags (1 simulated, 2 can transmit, 4 armed, 8 STATUS_GET, 16 RX_ENABLE 2), most frames per burst (90), soft bits (4) |
| 02 TX_BEGIN | → | burst id u16, frames u8, CRC-32 over all frame bytes, valid for ms u16 |
| 03 TX_DATA | → | burst id, first index u8, then n × (kind u8, 46 coded bytes), n ≤ 20 |
| 04 TX_COMMIT | → | burst id |
| 05 TX_ABORT | → | burst id |
| 90 TX_STATE | ← | burst id, state, reason, radio ms u32 |
| 06 RX_ENABLE | → | 0 off, 1 hand over received frames, 2 the same **and this computer answers HD DATA** (only with flag 16; an older radio drops the message as damaged) |
| 91 RX_FRAME | ← | reception id u16, sequence u8, kind u8, radio ms u32, quality u8, 184 bytes soft values |
| 92 RX_END | ← | reception id, frames u8, radio ms u32 |

Operations 10–15 and A0–A5 are HD LIVE's ([HD_VOICE_SERIAL](../fp3/HD_VOICE_SERIAL.md)), 07 and 93 are STATUS_GET and STATUS ([HOST_CONTRACT](../fp3/HOST_CONTRACT.md)).

Frame kinds: 1 header, 2 data. TX states: 1 accepted, 2 on air, 3 done, 4 refused, 5 aborted, 6 expired. Reasons: 1 radio busy, 2 channel busy, 3 not armed, 4 burst damaged, 5 too long,
6 no transmitter in this firmware, 7 the operator took over.

## Receive only

The radio has no transmitter for HD frames. It answers HELLO with flags 0, 90 frames and 4 soft bits, and **every TX_BEGIN and TX_COMMIT with TX_STATE *refused*, reason 6**.

- **RX_ENABLE lapses 30 s after the last HELLO or RX_ENABLE.** The computer sends both every 10 s, so a crashed program leaves the serial line quiet.
- Header frames are handed over even when their CRC would fail: the computer combines the copies.
- `sequence` counts from the start of a reception, also over frames that got lost on the line. `radio ms` tells a restarted radio, whose reception ids begin again, from the one before.

The computer side (`rxsession.RxSession`) takes any transport with `write` and `on_read`:

| What happens | What it does |
|---|---|
| Radio never answers | asks 6 times, then once a minute; shows *no answer* |
| Radio stops answering | *lost* after 35 s; goes on asking |
| Other version, other soft format, or a simulated radio on a real line | *unsupported*; takes no frames |
| RX_END lost | hands over the frames after 1 s of silence |
| Message lost, repeated or damaged | dropped, counted; the error correction and the whole-object check decide |

In the Gateway a tap takes the port-3 frames out of the byte stream before the M17 SDK sees it. All other bytes pass unchanged. The line rules still count HD frames as "the radio is sending", so the
Gateway writes nothing during a reception. M17 messages that arrive during an HD reception are handled after it.

## Rules for a radio that transmits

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

`RawHost.transmit` raises `TransmitDisabled` for a real radio unless **both** hold: the program made the host with the literal `radio_tx=True` (the default is `False`, and no environment variable changes it), and the radio's HELLO says that
it can transmit. The radio decides last: its operator's permission, the TX inhibit and the radio's checks ([contract](../fp3/HOST_CONTRACT.md)). The package contains no serial transport.
