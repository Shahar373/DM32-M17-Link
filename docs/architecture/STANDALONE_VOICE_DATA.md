# Standalone M17 voice + data on the radio: design (Phase 5B)

**Status: design.** The 1600 codec and the stream framing are implemented in `m17link-experimental` and
host-verified; the on-radio *data source and sink* described in section 3 are **not implemented**. Today the 8 data
bytes of each transmitted voice+data frame are zeros unless a source is registered, and none is. Nothing here was
tested on the radio. The supported voice + data mode remains host-assisted (mode B,
[PROTOCOL_CAPABILITIES.md](../protocol/PROTOCOL_CAPABILITIES.md)).

## 1. Goal

A DM-32UV with no PC attached sends and receives M17 voice + data (stream type 3: Codec 2 1600 voice and 8 bytes of
data per 40 ms frame, 1600 bit/s each), so that short text, position or telemetry travel with the voice, and other M17
equipment interoperates.

## 2. What already exists (overlay 0005)

| Part | Where | Status |
|---|---|---|
| 1600 decode of received type-3 streams, in two 20 ms halves | `m17Voice.c`, `c2x1600_decode_half` | implemented, build-verified, host-verified |
| Received data half forwarded to the host over KISS (when a host is attached) | M17Link tap (overlay 0002) | host-verified |
| 1600 encode from local PTT, LSF type follows the setting | `m17Voice.c`, `radio_m17.c`, menu "My voice codec" | host-verified |
| Data half of each TX frame from a registered callback | `m17VoiceSetTxData(m17_voice_data_t)`; asked once per frame, at the second half, in the audio callback; a dropped frame pair carries no data, so bytes are not lost | implemented; **no source registered** |
| Timing and counters | `m17link.c1600_*`, `c2.c1600_*` | host-verified |
| TX protections (central TX gate, band limits, TOT, busy lockout, runtime inhibit) | unchanged: voice+data is ordinary local-PTT voice | as for 3200 |

## 3. What is missing, and the design

### 3.1 A data source ring (TX)

A small lock-free ring (e.g. 512 B) owned by an `m17link_vd` module. The `m17_voice_data_t` callback runs in the audio
callback, so it only pops: at most 8 bytes, no locks, no allocation, constant time. Producers (any task) push whole
messages under a short critical section and are refused when the ring is full.

Framing in the 8-byte slots (on air it is opaque data; only M17Link peers interpret it):

- byte 0: `type << 4 | seq` (type 0 idle/fill, 1 text, 2 position, 3 telemetry, 15 host-opaque);
- bytes 1–7: payload; a message spans consecutive slots, the first slot's payload begins with its length, and the
  last slot ends with a CRC-8 over the message.
- An idle frame is all zeros, which is what the radio sends today, so a receiver that ignores data sees no change.

At 7 payload bytes per 40 ms that is 175 B/s: a 60-character text takes about 0.4 s of a transmission.

Producers, in order of value:

1. **Text** typed on the radio (the existing SMS editor) and queued for "send with next PTT".
2. **Position** from the GNSS receiver, once per transmission (≈ 16 B).
3. **Host-opaque**: when a host is attached, KISS port 2 bytes (today the host sends whole frames instead; that path
   stays).

### 3.2 A data sink (RX)

The receive path already has the 8 data bytes per frame (the voice half goes to the decoder). A sink in the radio's
provider task reassembles messages by the framing above, checks the CRC, and hands text to the existing message
store and UI notification, position to the contact/last-heard view. Unknown types and bad CRCs are counted and
dropped. Received bytes are still forwarded raw to the host when one is attached.

### 3.3 Settings and UI

- "My voice codec: 1600+data" (exists).
- New: "Send text with next PTT" in the message menu; "Beacon position in voice+data" (off by default).
- Received data shows like an SMS, marked as M17 voice+data, with the sender's callsign from the LSF.

## 4. Constraints

- **Transmission authority does not change.** Data never keys the transmitter: it only rides in a transmission the
  operator starts with local PTT on an authorised channel, through the central TX gate with all protections. Host
  data likewise only fills slots of a locally authorised transmission. No remote PTT is added.
- **CPU.** The source pop and sink parse are a few hundred cycles per 40 ms, negligible next to the codec; the budget
  question is entirely the codec's (C1).
- **Memory.** Ring 512 B, reassembly 256 B, code a few KB, against 179,624 / 211,456 B RAM used today in the
  experimental image (see [profiles](../../firmware/profiles.md)).
- **Licence.** No new third-party code; the codec's licence status is in
  [CODEC2_LICENCE_PATHS.md](../development/CODEC2_LICENCE_PATHS.md).

## 5. Verification plan

1. Host tests: ring under concurrent producers; framing round trip with loss, duplication and corruption; the audio
   callback's pop never blocks (fake RTOS); sink reassembly fuzzed.
2. Host end-to-end: experimental firmware TX path → M17 modulator → this project's demodulator → sink, in the host
   simulation; and against the SDK's voice+data decoder.
3. Radio, after C1–C6 pass and under the operator's RX+TX test plan: receive-only first (an SDR or second radio
   transmitting into the DUT through attenuation), then a separately authorised TX test into a dummy load.

## 6. Order of work

Sink before source (receive is lower risk), then text source, then position. Each lands in `m17link-experimental`
only, behind `CONFIG_M17LINK_C2_1600`.
