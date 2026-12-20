# DM32 direct voice: implementation audit (Round 11, P5)

Labels: **HOST** (arithmetic, parser), **SIMULATION**, **SYNTHETIC**, **HARDWARE**. Nothing here is HARDWARE: no radio was
connected, nothing was transmitted. Offline checks: `tests/unit/test_dm32_voice_interface.py` (HOST).

## 1. Status in one table

| Direction | Gateway side today | What is missing | Owner |
|---|---|---|---|
| Radio voice -> Gateway (RX) | **Not implemented.** `Capabilities.rx_voice = False`. The backend subscribes to no stream port. The radio announces RX_STREAM (cap bit 0) only when its firmware forwards streams; the line discipline already protects against a stream arriving unannounced (rule 1) | Firmware forwards stream frames (F1 `rx_active` exists, forwarding does not); Gateway: a stream assembler that feeds `VoiceService.inbound()` | firmware, then Gateway |
| Gateway voice -> radio (TX) | **Refused with a reason**: `transmit()` returns `ok=False`, "this backend sends text only (voice: firmware contract item)". `tx_voice = False`, `voice_modes = ()` | Firmware `TX_STREAM` (cap bit 2) with half-duplex PTT ownership; Gateway: encoder to 26-byte stream frames, pacing | firmware, then Gateway |
| Position (data, not voice) | Implemented this round, see [DM32_GPS_INTEGRATION](DM32_GPS_INTEGRATION.md) | | Gateway |

Nothing was weakened: the DM32 stays a text and position backend until the firmware announces the stream capabilities.

## 2. Stream timing

* One M17 stream frame = **40 ms** (25 per second). The SDK's `kiss.stream_frames()` numbers them `fn = 0, 1, ...` (15 bits) and sets
  EOS on the last; the LICH counter cycles 0..5 so six frames carry the 30-byte LSF.
* A KISS stream frame is **26 bytes** on port 2: 5 LICH bytes, 1 counter byte, 2 FN/EOS bytes, 16 payload bytes, 2 CRC bytes.
* The Gateway's `VoiceService` already measures reception in stream frames (`frames_span`) and clamps at 125 s
  (`RX_MAX_S`); that bound applies unchanged to a DM32 stream.
* Pacing for TX is the radio's job in the proposed firmware (the host sends ahead, the radio plays at 40 ms); the Gateway must not
  assume it can stream in real time over a shared half-duplex line. **Not verified.**

## 3. Codec 2 3200 and 1600

| Mode | Codec bytes per 40 ms stream frame | Rest of the 16-byte payload | Check |
|---|---|---|---|
| 3200 | 16 (two 8-byte, 20 ms Codec 2 frames) | none | 16 x 8 / 0.04 = 3200 bit/s (test) |
| 1600 | 8 (one 8-byte frame) | 8 bytes of data (the VD slot) | 8 x 8 / 0.04 = 1600 bit/s (test) |

The Gateway counts a stream frame as 16 bytes in 3200 and 8 bytes in 1600 (`voice.py`); the Round 11 clamp bug (codec frames mistaken
for stream frames) was found by a test and fixed.

## 4. KISS bandwidth and framing (HOST arithmetic)

* 26 bytes x 25/s = **650 B/s** of stream frames. With KISS framing (FEND, command byte, FEND) and the worst case in which every
  byte needs escaping, 1.8 kB/s at most.
* At 115200 baud and 10 bits per byte the line carries 11.5 kB/s: voice uses about 5.6 % typically and under 16 % worst case.
  Bandwidth is not the constraint. **Half-duplex ownership is.**

## 5. UART direction conflicts and session retention

* One UART carries host writes (status polls, text, "Host TX?") and the radio's own writes (forwarded stream, inbound messages).
  [DM32_LINE_DISCIPLINE](DM32_LINE_DISCIPLINE.md) rule 1: from the first unsolicited byte the Gateway writes nothing until the
  line has been quiet; `health.line.wire` counts violations and is expected to stay 0.
* While a call is forwarded the Gateway cannot poll, so the radio's host session (timeout) must outlast the call. The firmware's
  session hold (bit 11, PR #29/#36) exists for this; the Gateway sends one keepalive after the call (POST_CALL). SIMULATION only.
* TX of a voice stream would need the same exclusivity in the other direction: no status poll or arm request while the stream is
  being written. The line rules would have to learn "TX stream active". **Not implemented** (no TX stream exists to test).

## 6. Remaining firmware dependencies (not edited from this branch)

1. Forward RX stream frames on port 2 and announce `RX_STREAM`.
2. Accept TX stream frames from the host, announce `TX_STREAM`, and own PTT, LSF and CAN.
3. Report the stream result (frames sent, underrun) so the Gateway can record `radio_reported` evidence, never "delivered".
4. Keep the host session alive across a forwarded call, and across a transmitted stream.

## 7. Gateway work after the firmware lands (estimate)

Stream assembler (frame number gaps -> measured loss, EOS -> tail known), TX encoder and pacing, capability-driven UI (already
capability-driven for text), line rules for TX. All additive; the simulated DM32 (`simfixture`) gets a stream source first so the
assembler can be tested before any hardware.

## 8. Offline RX interface checks (Round 12, P4)

`tests/unit/test_dm32_voice_interface.py` drives the real SDK client parser (no port, no radio; HOST): a **zero-length stream frame is
a loss marker** (`RxLoss`), not voice; a stream payload of the wrong size or with a bad LSF is counted `rx_malformed` and never
delivered; a received stream is header (`RxLsf`), frames (`RxStream`), the last one with `eos`. Whether the DM32 firmware forwards
a voice stream at all, and how long a session is retained, stays a firmware item (K45). Digital voice TX remains separately scoped.
