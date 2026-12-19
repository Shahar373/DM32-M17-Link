# M17Link VD: application data for voice+data streams and packets (version 1)

VD ("voice data") is a small application protocol carried **inside ordinary M17 frames**: in the 8 data bytes of each
Codec 2 1600 voice+data stream frame (stream type 3), and as the payload of an M17 packet of type 0x00 (RAW). It does
not change the physical layer, the LSF, or how any other M17 equipment handles these frames: a radio that does not
know VD hears normal 1600 voice and sees an unknown RAW packet.

Implementations: C `firmware/apps/m17l_vd.[ch]` (radio and host tests), Python `host/sdk/python/m17link/vdata.py`.
Both are checked against the same vectors, `tests/vectors/m17l_vd_vectors.json`.

**Status:** host-verified (unit tests, fuzzing, two simulated radios in uiSim). Not tested over the air or between two
real radios. No other M17 implementation speaks VD; it is this project's own format.

## 1. Message

All multi-byte fields are big-endian.

| Field | Size | Meaning |
|---|---|---|
| magic | 1 | `0xD1`: high nibble `D` = VD, low nibble = version 1. Other versions are ignored |
| type | 1 | 1 text, 2 location, 3 battery, 4 status, 5 telemetry, 6 ack, 7 link test, 8 echo |
| flags | 1 | bit 0 `ACKREQ` (the sender asks for a receipt), bit 1 `DST` (a destination follows the id); others must be 0 |
| id | 2 | the sender's message number (duplicates and receipts refer to it) |
| dst | 6 | only with `DST`: the 48-bit M17 address (base-40) the message is for; without it, whoever the LSF addresses |
| len | 1 | body length, at most 98 |
| body | len | per type, below |
| crc | 2 | CRC-16, M17's polynomial 0x5935, initial 0xFFFF, over every byte before it. Check value for "123456789": 30507 (0x772B) |

A whole message is at most 112 bytes.

| Type | Body |
|---|---|
| 1 text | UTF-8, 1..80 bytes, valid UTF-8, no NUL |
| 2 location | lat_e7:i32 lon_e7:i32 alt_m:i16 flags:u8 (bit 0: altitude valid). **Sent only after the operator turns position sharing on** |
| 3 battery | mv:u16 percent:u8 (255 unknown) charging:u8 |
| 4 status | code:u8 (1 available, 2 busy, 3 QRT, 4 mobile, 5 emergency test, 255 custom) [UTF-8 text] |
| 5 telemetry | n × (channel:u8 value:i32), 1 ≤ n ≤ 18 |
| 6 ack | acked_id:u16 result:u8 (0 ok, 1 duplicate, 2 rejected) |
| 7 link test | seq:u32 tx_ms:u32 seed:u8 pattern (PRBS-9 seeded from seq, up to 80 bytes) |
| 8 echo | seq:u32 tx_ms:u32 rssi_dbm:i16 bit_errors:u16 (the responder's answer to a link test) |

A receiver drops a message whose magic, flags, length, body or CRC is wrong (counted as `apps.vd_crc_fail` or
rejected), and a message with the same (source, id, type) seen in the last 10 minutes (16 remembered; counted as a
duplicate; a duplicate that asked for a receipt is answered "duplicate").

### 1.1 Location format B (proposal, Phase 16: host and simulation only)

**Status:** specified and host-tested only. **No firmware profile sends or accepts it** (`M17L_VD_LOC_V2` is 0 in
every radio image). It is the "option B" of [GPS_FIRMWARE_AUDIT.md](../station-map/GPS_FIRMWARE_AUDIT.md) §7.

| Bytes | Field | Meaning |
|---|---|---|
| 0–10 | v1 body | unchanged: `lat_e7:i32 lon_e7:i32 alt_m:i16 flags:u8` |
| 11–14 | `fix_time:u32` | UTC seconds since 1970 of the fix; 0 = unknown |
| 15 | `src_q:u8` | bits 0–2 source: 0 GPS (the radio's receiver), 1 fixed (typed in), 2 DMR, 3 other, 4 host NMEA; bits 3–4 fix dimension: 0 unknown, 1 2D, 2 3D; bits 5–7 must be 0 |

A receiver tells v1 from format B by the body length (11 or 16). Rules:

- A `fixed` source is **never shown as a GPS fix**: the host converts it with `fix_valid = false`, so the Station
  Map drops its coordinates and shows "No GPS fix".
- A v1 body has no fix time and no source: shown as "fix time unknown", never as a current GPS position.
- **Compatibility:** a radio built without `M17L_VD_LOC_V2` (every image today) drops a 16-byte location body as
  malformed (`m17l_vd.c` `body_ok`). It never misreads it as v1. Enabling format B on any radio therefore needs every
  receiving radio updated first, or a sender that sends v1 to old receivers.
- **Payload cost:** 24 bytes on the wire instead of 19. That is 4 voice+data slots instead of 3, so +40 ms of a 1600
  transmission. As a packet: +5 bytes.
- **Future M17 META GNSS:** the host already decodes META GNSS (`m17link/location.py`, `core/src/m17_packet.c`).
  Format B carries what META GNSS lacks (fix time, source). The two can coexist: a META GNSS receiver ignores VD.

Implementations: C `m17l_vd_set_location2` / `m17l_vd_get_location2` (compiled only with `M17L_VD_LOC_V2`; tests
`tests/unit/test_m17l_location.c`, built twice), Python `m17link.location` (`accept_v2=True`) and
`m17link.vdata.decode(..., loc_v2=True)`, Station Map `adapters/m17.py`.

## 2. In a voice+data stream

Each 40 ms frame carries 8 data bytes, one **slot**:

```
ctl = 0x00                          idle: nothing to send (what every frame carries otherwise)
ctl = 1 S nnn sss  + up to 7 bytes  bit 7 set; S = first slot of a message; nnn = bytes used - 1; sss = slot sequence mod 8
```

A message is cut into ⌈length / 7⌉ slots: a 20-byte text takes 3 slots (120 ms of speech). Stream frames have **no
CRC of their own**, so the receiver drops the message under way when a frame is lost, the slot sequence breaks, or
a new first slot arrives; the message CRC catches everything else. Text messages and receipts are queued twice (reports once) so
that one lost frame does not lose them.

The slots are produced in the audio callback, which copies at most 7 bytes from a bounded single-producer
single-consumer queue and never waits: **voice is never delayed for data**. With nothing queued the frame carries
idle bytes. Data only travels while the operator is transmitting 1600 voice: the firmware never keys the transmitter
to send stream data.

## 3. As a packet

An M17 packet of type 0x00 (RAW) whose payload is one whole message (the packet's own CRC also applies). Packets go
through the radio core's single message slot and every normal TX check (band, inhibit, timeout, busy channel,
the M17Link TX guard).

The radio's Messages app sends **plain text without a receipt as a standard M17 SMS (type 0x05)**, so any M17 radio
can read it, and text that asks for a receipt as a VD packet.

## 4. Receipts and reports

> **Experimental (off by default):** [RELIABLE_MESSAGING.md](RELIABLE_MESSAGING.md) defines an acknowledgement sent as an
> independent packet (no PTT) with bounded retries and a stricter duplicate filter. The wire format here is unchanged.

- A radio with "Send receipts" on answers a message addressed to it that asked for one with an `ack` (`DST` = the
  sender). The ack is queued as stream data and **leaves with that radio's next 1600 voice transmission**: it does
  not key the transmitter. The sender shows *delivered* when it arrives.
- Battery and position reports likewise ride only on the operator's own 1600 transmissions, only when the operator
  turned them on (both off at every power-up), at most once per transmission.
- The link tester is the one feature that sends packets without a message being written each time; see
  [LINK_TESTER.md](../architecture/LINK_TESTER.md) for its limits.

## 5. Versioning

A later version changes the magic's low nibble. Receivers ignore versions they do not know (they are not errors).
Unknown flags make a v1 message invalid. New types may be added in v1; a receiver drops a type it does not know (v1 receivers know 1–8).
