# KISS interface (host ⇄ DM32)

Status: **IMPLEMENTED + SIMULATION_VERIFIED** on the host side (C codec, Python SDK, simulated TNC).
Firmware side: **implemented** in `firmware/host_interface/m17_tnc.c` and `m17link_port.c`, linked into RadioFoundry
by `firmware/rf_tree/core/m17link/m17link_rf.c` (HOST and SIMULATION verified). The host TNC path has never run
against a real DM32. **HARDWARE_UNVERIFIED**.

## 1. Base standard

We use the official **"M17 KISS Protocol" Version 0.1** (Rob Riggs WX9O), repository
`M17-Project/M17_KISS` @ `86e9b5d3ccc249531b9a895926ffd41078b974b2`. This text used to be the KISS appendix of the
M17 spec and was moved out at spec 1.4.0. The current spec, 2.2.0, contains no KISS text.

Framing is standard KISS: `FEND 0xC0`, `FESC 0xDB`, `TFEND 0xDC`, `TFESC 0xDD`. The type byte is `port<<4 | command`.
We also escape the type byte, which only matters for ports 12 and 13; M17 never uses them.

| Port | Type | Content, host → TNC | Content, TNC → host |
|---|---|---|---|
| 0 basic packet | `0x00` | Application payload, 1–822 bytes. The TNC prepends RAW `0x00` and builds the LSF (SRC = **the radio's own callsign**, DST = `@ALL`; v0.1 says "TNC identifier", but on air the station must identify itself) and the CRC. | Payload of a received **RAW** packet with a valid CRC, without the specifier or CRC. |
| 1 full packet | `0x10` | 30-byte LSF (CRC valid, packet mode) + type specifier + data + 2-byte packet CRC. | Same layout. Sent for every received packet with a valid CRC. |
| 2 stream | `0x20` | A 30-byte stream LSF, then 26-byte frames: LICH chunk (5), `cnt<<5` (1), FN with EOS in bit 15 (2), payload (16), CRC over bytes 6–23 (2). | Same. A **0-byte** frame means the signal was lost before EOS, or a TX underrun or early stop. |

Commands: `1` TXDELAY, `2` P, `5` FullDuplex are accepted. `3` SlotTime and `4` TXtail have no effect, as the
document specifies.

### Decisions where v0.1 is ambiguous

- **Port 0 prefix.** We follow `thombles/m17rt`, the only maintained open TNC: it adds the RAW specifier, so the
  maximum payload is 822 bytes.
- **Port 1 CRC.** The host includes the packet CRC (m17rt behaviour). The TNC rejects a frame whose CRC does not check
  and transmits nothing.
- **Stream RX.** The core receiver forwards only frames that pass its integrity gate (`trusted`). A Mobilinkd-style
  24-byte frame (no CRC) is accepted on input. Our TNC always sends 26 bytes.
- **Polarity.** v0.1 says polarity must be adjustable but gives KISS no way to do it. Our extension provides one (below).

## 2. M17Link control extension, version 1

This is a **separate, versioned extension**. It does **not** add ports or redefine standard commands. It travels in
the standard SetHardware command (`cmd 6`) on port 0, and every payload starts with the magic `"M17L"`. A plain M17
KISS TNC ignores it, so the host must treat a timeout as "extension not present". Other vendors' SetHardware payloads
(for example Mobilinkd `0xC1 …`) cannot be confused with it.

```
request : 'M' '1' '7' 'L'  version(1)  opcode(1)  seq(1)  args…
response: 'M' '1' '7' 'L'  version(1)  opcode|0x80 seq   results…
error   : 'M' '1' '7' 'L'  version(1)  0xFF       seq    original_opcode  error_code
```

| Opcode | Name | Args → result |
|---|---|---|
| 0x01 | PING | any → the same bytes |
| 0x02 | GET_INFO | – → protocol version (1), capabilities (u32 BE), max TX seconds (u16), firmware string (len+bytes), profile string (len+bytes) |
| 0x03 | GET_STATUS | – → armed, arm_pending, stream_active (3×u8), then six u32 counters: tx_bursts, tx_refused, underruns, dropped_host_frames, dropped_rx_frames, protocol_violations |
| 0x04 | TX_DISARM | – → –. **Always honoured.** Aborts any queued or active TX. |
| 0x05 | TX_ARM_REQUEST | – → armed(u8). This only *requests* arming. The radio arms only after the **operator confirms on the radio**. RX-only builds answer `ERR_NOT_ALLOWED`. |
| 0x06 | SET_POLARITY | rx_invert, tx_invert → – |
| 0x07 | ABORT | – → –. Cancels TX and flushes queues. Does not change the armed state. `m17link-fp3-full` also takes back a packet that already waits in the radio for a clear channel (as TX_DISARM does there); older images send it. |
| 0x08 | QR_GET | – → version, flags, set_seq, set_status, quick reply record. Only with QUICK_REPLIES (section 2.3). |
| 0x09 | QR_SET | quick reply record → status, set_seq. Only with QUICK_REPLIES (section 2.3). |

Error codes: 1 unknown opcode, 2 bad length, 3 not allowed, 4 busy, 5 version.
Capability bits: RX_STREAM 0, RX_PACKET 1, TX_STREAM 2, TX_PACKET 3, BERT 4, VOICE_3200 5, VOICE_1600 6,
STATUS_EXT 8, QUICK_REPLIES 9, GATEWAY_META 10 (section 2.4), SESSION_HOLD 11 (section 2.5), RELIABLE 12 (section 2.6), DEVICE_STATUS 13 (section 2.7), RX_EVENT 14 (section 2.4.1), **SIMULATION 15**, HDRAW receive 16 and transmit 17 (section 2.8), HD voice receive 18 and transmit 19
([FP3 host contract](../fp3/HOST_CONTRACT.md)). A simulator always sets bit 15. Tools print a warning when it is set, so that a simulated result is
never reported as a hardware result.

### 2.1 Status extension (capability STATUS_EXT, bit 8)

Additive (CR-003..006). Only a TNC that sets capability bit 8 appends these bytes; without it, GET_INFO and GET_STATUS
are byte for byte the v1 answers above. A host reads what it knows and ignores the rest, so a v1 host is unaffected.

**GET_INFO** appends, after the profile string: `info_ext_version` (1), `channel_can` (u8, 0..15; 0xFF unknown), own
address (6 bytes, base-40 big-endian, 0 when the radio has no callsign or is not on an M17 channel).

**GET_STATUS** appends 24 bytes after the 27 v1 bytes (`status_ext_version` 3, Phase 9). Bytes 0..11 are the layout
Session 1 proposed (and its `kiss.parse_status` reads); bytes 12..16 are added by version 2; bytes 17..23 by version 3.
Bytes 0..16 have the same meaning in versions 2 and 3, so a version 2 host reads a version 3 answer unchanged. Images
built before Phase 9 (for example the `fef59f1` diagnostic package) answer version 2 with 17 bytes.

| Byte | Field | Meaning |
|---|---|---|
| 0 | status_ext_version | 3 (2 in images before Phase 9) |
| 1 | flags | bit 0 `on_air`: a host stream is in the TNC or still queued or on air in the radio (after the EOS frame too). bit 1 `tx_inhibit`: the profile has no TX or the radio refuses every TX now (TX inhibit setting, RX-only channel or build). bit 2 `channel_busy`, bit 3 `rx_active`: valid only when byte 16 has bit 0x20 (radios with GATEWAY_META, section 2.4; others leave them unknown) |
| 2..5 | zero_fill (u32) | stream frames the radio filled with zeros because the host's frame was late (since boot). 0xFFFFFFFF unknown |
| 6..9 | tx_completed (u32) | host streams the radio aired to their EOS frame |
| 10 | channel_can | the CAN the radio transmits with (its channel's, not the host's) |
| 11 | last_refusal | 0 none, 1 not armed, 2 TX inhibit, 3 busy channel, 4 source callsign mismatch, 5 not an M17 channel or no callsign, 6 encryption requested, 7 previous transmission still on air, 8 TX not in this profile, 9 maximum TX time, 10 the radio declined (its own checks), 11 the radio's stream queue was full (frame dropped), 12 armed, but no control request right before (section 2.9) |
| 12 | last_result | 0 none, 1 SENT (aired to EOS), 2 SENT with zero-filled frames, 3 aborted (ABORT, disarm, another port), 4 underrun (80 ms watchdog), 5 maximum TX time, 6 refused (see byte 11), 7 the radio ended it before the EOS frame aired, 8 packet handed to the radio's TX pipeline (air time not confirmed), 9 stream handed off (this radio reports no end) |
| 13 | result_seq | increments with every new result or refusal (wraps): a host sees that something happened even when the code repeats |
| 14, 15 | queued, capacity | host stream frames waiting in the radio, and its ring size (8). 0xFF unknown |
| 16 | valid | which radio-side fields the radio filled: 0x01 zero_fill, 0x02 on_air/end, 0x04 queue, 0x08 inhibit, 0x10 refusal, 0x20 channel activity; **0x40** `packet_result` becomes the packet's real end and `tx_bursts` counts it on air (section 2.9) |
| 17 | stream_id | v3: moves by one for each stream LSF the TNC handles (accepted or refused; wraps). An LSF refused because the previous stream is still on air does not move it |
| 18 | stream_result | v3: the outcome of stream `stream_id`, codes as byte 12. 0 (none) while that stream is open or draining |
| 19 | stream_refusal | v3: the refusal code of stream `stream_id` (byte 11's codes), 0 none |
| 20 | stream_drops | v3: frames of stream `stream_id` the radio's queue refused (saturates at 255). Never a result |
| 21 | packet_id | v3: moves by one for each packet submission (queued or refused; wraps) |
| 22 | packet_result | v3: 8 (queued) or 6 (refused) for packet `packet_id` |
| 23 | packet_refusal | v3: its refusal code, 0 none |

Completion (CR-005): `stream_active` (v1 byte 2) drops when the TNC takes the EOS frame, while up to 8 frames may still
be in the radio's ring. A host that must not start the next transmission early waits until `on_air` is 0, then reads
`last_result` with a new `result_seq`. SENT means the radio transmitted the stream through its last
frame. Single frames may still be missing: one that was lost on the cable, or a moment in which the modem ran dry, does not change the result (S8-78).
It is no delivery receipt: nothing says that anyone received it.

**Known fault (S8-74):** every image before FP3.1, the installed FP3 (`5ea1b0d`) too, reports 7 for a stream that went out whole; FP3.1's `m17link-fp3-full`,
`m17link-dedicated` and `m17link-engineering` report 1 or 2
([STREAM_END](../fp31/s3/STREAM_END.md)).

Result ownership (S2-B, version 3): `last_result` and `result_seq` are shared by every transmission, and a stream
frame refused for a full queue moves `result_seq` without a new `last_result`. A host that sends packets while a
stream drains, or that shares the TNC with another client, can therefore read another transmission's outcome as its
stream's. A version 3 host instead reads `stream_id` before sending the LSF, expects it to move by exactly one, and waits
until `stream_result` is not 0. If it moves by more than one, another stream reached the radio and the outcome is
unknown. `stream_drops` > 0 means the stream's datagram is damaged. Packets report through `packet_id` and
`packet_result` and never change the stream fields. Version 2 fields are unchanged, so version 2 hosts keep
their behaviour, and Studio's TX lease (CR-007) still serializes its own transmissions.

### 2.3 Quick reply sync (capability QUICK_REPLIES, bit 9; Phase 9.5)

Reads and replaces the radio's whole quick reply list. The record is `m17link.quick_replies` v1
(docs/architecture/QUICK_REPLY_BACKEND.md section 2). Firmware without the capability answers both opcodes with
`ERR_UNKNOWN_OPCODE`. Quick replies are configuration: QR_SET never keys the transmitter, needs no arming and works
with TX inhibited. Nothing goes on the air.

QR_GET answer:

| Byte | Field | Meaning |
|---:|---|---|
| 0 | version | 1 (`M17L_QSYNC_VERSION`) |
| 1 | flags | 0x01 PERSISTENT: the list survives a power cycle (0 on every image today: RAM only). 0x02 PENDING: a SET waits for the radio's UI task, so no record follows. 0x04 NO_SNAPSHOT: the messenger has not started, so no record follows |
| 2 | set_seq | the sequence number of the latest SET accepted for applying (u8, wraps) |
| 3 | set_status | that SET's result once applied (0 ok, otherwise the record status codes), 0xFF before the first SET |
| 4.. | record | the list as the radio holds it, with the radio's limits in bytes 4 (max_bytes) and 5 (slots) |

QR_SET answer: `status, set_seq`. Status 0 means accepted for applying, not yet applied. Any other status means
the radio refused the record whole: nothing is queued and set_seq is 0. Status codes are
`m17l_quick_status_t`: 1 format, 2 crc, 3 version, 4 count, 5 long, 6 text, 7 id, 8 dup_id. `ERR_BUSY` means an
earlier SET has not been applied yet. `ERR_BAD_LENGTH` means an empty QR_SET, or a QR_GET with arguments.

Sequence for a host:

1. Send QR_GET. The record's bytes 4 and 5 give the radio's limits, so validate against them.
2. Send QR_SET and keep the returned set_seq.
3. Repeat QR_GET until set_seq matches and PENDING is clear, then check set_status and compare the record with
   what was sent. A different set_seq without PENDING means another client replaced it, and the result is unknown.

In the firmware the TNC runs in the host task and the messenger in the UI task. QR_SET checks the record
(`m17l_quick_check`, a pure function) in the host task and copies it into a one-slot exchange
(`firmware/apps/m17l_qsync.h`). The UI task applies it on its next tick, so no task writes another task's data.
The critical section covers only the exchange's state changes; copies and the CRC run outside it.
`KissClient.quick_replies_get` and `quick_replies_set` implement the host side.

### 2.4 Gateway metadata (capability GATEWAY_META, bit 10; post-RC1)

For the vehicle gateway (requests F1–F5 of `gateway/docs/integration/FIRMWARE_HANDOFF.md`). Additive: no new port, no
changed byte. Built only with `CONFIG_M17LINK_GW_META=y` (profile `m17link-preview-next`); every other image, RC1
included, answers as before and does not set bit 10. HOST and SIMULATION verified; **HARDWARE_UNVERIFIED**.

**Channel activity (F1).** GET_STATUS extension byte 1 bit 2 `channel_busy`: the squelch is open or the M17 receiver
is in a call. Bit 3 `rx_active`: the M17 receiver is in a call. Byte 16 sets 0x20. The radio samples both on every
20 ms poll of the host task, so a change shows within about 20 ms plus the host's polling interval.

**Host role (F5).** GET_INFO takes one optional argument, the host's role: 0 none, 1 gateway. Firmware without
bit 10 ignores it. With bit 10, two bytes follow the own address: `gw_ext_version` (1) and the role the radio took.
The role lasts until the host session ends (30 s without a valid KISS frame); a new host declares itself again. The
binding exposes it to the UI (`m17l_port_host_role()`). The radio does not show a "GW" indicator yet.

**RX_META (F3).** Unsolicited, on port 0 SetHardware, sent **only to a host that declared role 1**, so Studio and
older hosts never receive an unexpected frame:

```
'M' '1' '7' 'L'  version(1)  0x40  seq(u8, wraps)  kind  ref  rssi_dbm  quality  can  flags
```

| Field | Meaning |
|---|---|
| kind | 1 packet, 2 stream start (after its LSF), 3 stream end (after the 0-byte loss frame) |
| ref | 1, 2, 3 … per kind: packets the radio forwarded, or streams (start and end share it). Wraps. A gap means a reception the host did not see described. Not the TX `packet_id`/`stream_id` of section 2.1 |
| rssi_dbm | i8, the last RSSI the radio core measured during the reception (sampled every 20 ms), 0x7F unknown |
| quality | 0..100, 0xFF unknown. Packets and stream start: unknown. Stream end: 100 − 100 × (mean Viterbi corrections per frame ÷ 18); a frame not forwarded (LICH failed, more than 18 corrections) counts as 18 |
| can | the CAN in the LSF |
| flags | bit 0 `crc_ok` (always set: the radio forwards only packets whose CRC checked, and stream LSFs), bit 1 `location_vd`: the packet is an M17Link VD location message (RAW, magic 0xD1, type 2) |

An RX_META follows the frame it describes and never shares the staging buffer with it. It is information only, never
repeated: a host that misses one shows the signal as unknown.

**Positions (F2).** No change was needed. Every received packet with a valid CRC, the channel's CAN and no
encryption is forwarded while a host session is open: on port 1 (LSF, type, data, CRC), and on port 0 when its type is
0x00 RAW. M17Link VD location messages are RAW packets, so they already reach the host. `location_vd` in RX_META marks
them. Positions inside a 1600 voice+data stream arrive in the port 2 frames, for the host to decode.

**Voice RX while a gateway is attached (F4).** Received streams are forwarded on port 2 only while a host session is
open: a session opens with any valid KISS frame from the host and closes 30 s after the last one. A host that polls
GET_STATUS every 0.25 s keeps the session open indefinitely, but see the caution below and section 2.5: with
SESSION_HOLD a host needs no polling during a call. When it closes, the radio clears its RX queue, disarms host TX and
forgets the host role.

**Caution (DM32 cable, HARDWARE_UNVERIFIED).** The host's data line is also the radio's PTT line. On another radio with
the same jack, traffic in both directions at once latched the line low until a power cycle (RadioFoundry
`docs/spec/gotchas.md` 16.5), and `HARDWARE_PROFILE.md` says the host must not poll during calls. Polling while the
radio forwards a stream is exactly that pattern. Until hardware check H3 of
`docs/post-rc1/VOICE_OVER_CABLE.md` (PR #26) passes, a host should stop sending when `rx_active` is set or
port 2 frames arrive, and resume about 100 ms after the loss frame. Section 2.5 (proposal R2 there) keeps the session open for such a host.

### 2.4.1 Receive event ids: RX_META `EXT_ID` (capability RX_EVENT, bit 14; RC2.3 C5)

Section 2.4's RX_META cannot say which packet it measured: `ref` is not in the packet frame. With RX_EVENT the radio gives every
received packet a number and puts it in both frames. Built only with `CONFIG_M17LINK_RX_EVENT=y` (profile `m17link-rc23-c4`).
Nothing changes on the air. HOST verified; **HARDWARE_UNVERIFIED**. All multi-byte fields are big-endian. CRC-16 is the M17
packet CRC (polynomial 0x5935, start 0xFFFF).

**Asking for it.** The host adds a second GET_INFO argument, `[role, features]`. Feature bit 0x01 is RX_EVENT. Role `0xFF` keeps the
declared role as it is. The answer then ends with one more byte, the features that are on. It is independent of the gateway role.
The radio turns it off when the host session ends (30 s) and at **any GET_INFO without the features argument**, so an older host
that takes over the cable gets the frames it knows after its first GET_INFO. A host sends it only to a radio with bit 14. Without
the gateway role, only packet RX_META is sent, not stream RX_META.

**Port 1 frame.** Five bytes follow the packet's CRC:

```
LSF(30)  type  data  packet CRC(2)  |  0xE1  event id(2)  CRC-16(2)
```

The last CRC covers LSF CRC(2), packet CRC(2), `0xE1` and event id(2). A host cuts the tail only when this CRC and the CRC of the
packet before it are both right.

**RX_META.** `flags` has bit 2 (`0x04`, EXT_ID) and 12 bytes follow `flags`:

| Args byte | Field | Meaning |
|---|---|---|
| 0–5 | kind … flags | as in section 2.4 |
| 6 | ext_version | 1. Another version: the extension is not used |
| 7–8 | event id | u16, the same as in the port 1 frame |
| 9–10 | packet CRC | of the packet measured |
| 11–12 | LSF CRC | of its LSF (destination, source, type) |
| 13 | RSSI basis | 0 unknown, 1 raw (not dBm), 2 estimated, 3 calibrated |
| 14–15 | age | ms from the measurement to this frame, `0xFFFF` unknown |
| 16–17 | CRC-16 | over args 0–15 |

Later bytes are ignored. `rssi_dbm` is `0x7F` and the basis 0 when nothing was measured **during** this packet. The DM32 always says
*estimated*: its level is a fixed conversion of a chip register that was never calibrated on this board.

**Event id.** The receiver counts it for every packet with a valid CRC, before the queue to the host, so a packet dropped there
uses up its number. It wraps at 65536 and starts again when the radio restarts.

**Host rule.** Use a level only when event id, packet CRC and LSF CRC all agree, once, within a short time. The CRCs are a check, not
the identity: identical packets have identical CRCs. Never pair by order. In every other case the level is unknown.
`m17link/rx_assoc.py` implements this (0.5 s wait, ids known for 2 s, at most 32).

Example, written by the firmware's port code (SYNTHETIC level −87):

```
port 1:   0000129f4cdf0000a299b2df00000000000000000000000000000000ffa5 00d1090000080c12cd63c66903f7b9003fd004b6bf 807b  e1 0001 9a0f
RX_META:  4d31374c 01 40 00  01 01 a9 ff 00 05  01 0001 807b ffa5 02 000a 8183
```

### 2.5 Session hold (capability SESSION_HOLD, bit 11; post-RC1)

Lets a host stay silent for a whole received call. Additive: no new opcode, no changed byte. Built only with
`CONFIG_M17LINK_RX_HOLD=y` (profile `m17link-preview-next`, overlay 1630); every other image, RC1 included, closes the
session 30 s after the host's last frame as before and does not set bit 11. HOST and SIMULATION verified;
**HARDWARE_UNVERIFIED**.

When the host has been silent for 30 s, the radio keeps the session open, for RX only, while:

- a received stream goes on (its LSF seen, its end not yet, a frame within the last 1 s), or
- records the host has not yet read are queued, for at most 2 s after the last one (a packet just before the 30 s);

and then for 2 s after the last record of that reception. A frame from the host in that time turns it back into an
ordinary session, role included. After that the session closes exactly as without the hold. It is never held for more
than 300 s past the 30 s.

The same overlay's `CONFIG_M17LINK_HOST_TX_IDLE=y` (also in `m17link-preview-next`) makes every host port write wait
until the host has been quiet for 2 ms (50 ms at most), RadioFoundry's `HRC_HOST_TX_IDLE_MS`: the radio's half of one
direction at a time on the DM32 cable. It changes no byte of this interface.

What the hold does **not** keep: **TX rights lapse at 30 s of host silence as before** (the radio disarms host TX when
the hold starts; the operator has to confirm a new TX_ARM_REQUEST). Nothing is persisted, nothing is resent.

Host rules (the gateway's side; see [SESSION_HOLD_AND_PTT_LINE.md](../post-rc1/SESSION_HOLD_AND_PTT_LINE.md)):

1. Read bit 11 in GET_INFO. Without it, keep the section 2.4 caution: a host that must not write during a call loses
   the session after 30 s.
2. Write only when the link is idle: no port 2 frame or `rx_active` in the last 1 s, and the last GET_STATUS answer did
   not show `channel_busy`.
3. While idle, send one keepalive (GET_INFO with the role, or GET_STATUS) about every 20 s. Never poll faster than
   needed for the UI; never write while port 2 frames arrive.
4. After the loss frame (0-byte port 2), wait about 100 ms, then send one keepalive within 2 s: the session and the
   role carry on. If the host misses that window, the session has closed: open it again with GET_INFO and the role.

### 2.6 Reliable messaging (capability RELIABLE, bit 12; post-RC1, experimental)

Additive: no opcode, no byte changed. Set only by an image built with `CONFIG_M17LINK_RELIABLE=y` (profile
`m17link-preview-reliable`); every other image, RC1 and `m17link-preview-next` included, leaves it clear. HOST and SIMULATION
verified; **HARDWARE_UNVERIFIED**.

The bit tells the host what the radio does about [reliable messaging](RELIABLE_MESSAGING.md) (section 8.4):

- the radio repeats and tracks only the messages of its own messenger;
- a packet the host sends is aired once and never repeated by the radio: the host owns its retries;
- while a host that declared the gateway role (section 2.4) is attached, the radio shows a text addressed to its station but
  does not acknowledge it; the host owns the receipt.

It says nothing about the far station, and it changes nothing on the air.

### 2.7 Device status (capability DEVICE_STATUS, bit 13; post-RC1, experimental)

`GET_DEVICE` (0x0A) returns a read-only record: the operator's device role, the authorization of host TX, session state,
the channel, the last received station, counters and errors. It changes nothing in the radio and a role never authorizes
TX. Layout, rules and the capability matrix: [GATEWAY_SESSION_V1.md](GATEWAY_SESSION_V1.md).

### 2.8 Raw HD frames (capabilities HDRAW, bit 16, and HDRAW_TX, bit 17; FP3 images only, experimental)

The research images `m17link-fp3-hd-lab` (receive only) and `m17link-fp3-full` also use **port 3** data frames, for frames that are not M17. No other profile accepts or sends them, and neither the port nor
the bits are agreed outside this project. Bit 17 says that bursts can be sent; they need the same arming as ports 1 and 2.
Rules: [HOST_CONTRACT](../fp3/HOST_CONTRACT.md). Format: [RAW_FRAME_INTERFACE](../hd-data/RAW_FRAME_INTERFACE.md).

### 2.9 Who holds the permission (FP3 full, host contract revision 4)

Count the request number over all control requests. A packet or the start of a stream is taken only within **0.8 s** of a control request with the very next number; GET_STATUS right before it is the usual
one. Otherwise: refused with 12 "status not asked", the permission stays. A number more than 8 away, the same number again in a GET_INFO, or after 4 s of silence any number but the next comes from a new
program: the radio takes the computer's TX permission away and drops what waits. On opening the port send TX_DISARM, then GET_INFO. Earlier firmware keeps the permission until 30 s of silence.

A packet that waits through a reception goes out no earlier than 1.0 s after the last byte of it was handed over, so that the computer can still take it back.

A packet counts in `tx_bursts` when it goes on air, not when it is queued. `packet_result` for the same `packet_id` goes from 8 (queued) to 1 (sent), 7 (ended on air), 3 (taken back) or 6 (never went on air;
`packet_refusal` says why, 3 = the channel stayed busy; also counted in `tx_refused`). Earlier firmware counts at once and leaves the result at 8.

ABORT, disarm and a role change also take back a packet that waits in the radio for a free channel. Its result reads "aborted".

### 2.10 Automatic role and unit identity (FP3.1; capabilities IDENT, bit 20, and ROLE_AUTO, bit 21)

Operations 0x0B ROLE_GET, 0x0C HOST_ATTACH, 0x0D HOST_DETACH and 0x0E IDENT; 0x0F and bit 22 are reserved. Refusal 13: the
operator pressed PTT since the host attached. FP3 images set neither bit and answer "unknown operation". Attaching never
permits a transmission. Formats and rules: [ENABLING](../fp31/s3/ENABLING.md).

## 3. Safety rules the TNC must enforce (firmware requirements)

1. It powers up **disarmed**, and any data frame is dropped and counted as `tx_refused`. Arming cannot be done from
   the host alone.
2. **Maximum TX duration.** A stream or packet that would exceed the limit is cut or refused. RadioFoundry's existing
   TOT (180 s) and its 2.5 s M17 packet cap stay in force. The extension can only report the limit, never raise it.
3. **Underrun watchdog.** If no frame arrives for 80 ms (2 slots), the TNC stops, finishes the burst and sends a 0-byte
   port-2 frame.
4. **Bounded queues** in both directions: the oldest data is dropped and counted. Malformed frames (bad escape,
   oversize > 1024 bytes, wrong length, bad LSF CRC, `cnt > 5`) are dropped and counted.
5. During a stream, data on another port terminates the stream (as v0.1 specifies) and is counted as a protocol violation.
6. Frequency, power and mode are **not** settable over KISS. Airband (108–136 MHz) and broadcast FM are RX-only in the
   radio's core and board code, and nothing in this interface can change that.
7. **No impersonation, no encryption.** The SRC of every LSF the host supplies (ports 1 and 2) must equal the
   callsign configured on the radio. If it does not, the TNC refuses and counts `src_mismatch`. With no callsign
   configured, arming is refused. Packets with encryption-type bits set are refused. RadioFoundry likewise refuses M17
   TX without a callsign.
8. DM32-specific: the programming cable's serial line is also the PTT line. The firmware's `sharedptt` gate must stay
   enabled. The host never drives DTR or RTS (`SerialTransport` holds them low).

## 4. Implementation map

| Item | File | Status |
|---|---|---|
| C codec, incremental decoder, M17 helpers, control (freestanding, firmware-ready) | `host/kiss/include/m17link/kiss.h`, `host/kiss/src/kiss.c` | IMPLEMENTED, HOST_VERIFIED (13,841 checks plus fuzzing, clean under ASan/UBSan) |
| Python codec (same rules, cross-checked against C on random garbage) | `host/sdk/python/m17link/kiss.py` | IMPLEMENTED, HOST_VERIFIED |
| Transports: serial, TCP, simulator | `host/sdk/python/m17link/transport.py` | Serial/TCP: IMPLEMENTED, HARDWARE_UNVERIFIED. Simulator: SIMULATION_VERIFIED |
| Client: reader thread, bounded queue, control with seq/timeout, reconnect, paced stream TX, cancel | `host/sdk/python/m17link/client.py` | SIMULATION_VERIFIED |
| Simulated TNC (real core TX → baseband → real core RX) | `host/sdk/python/m17link/tnc_sim.py` | SIMULATION_VERIFIED |
| Firmware TNC state machine (portable C, fake-HAL tested, 1,232 B RAM, no 823 B stack copies) | `firmware/host_interface/m17_tnc.{h,c}` | IMPLEMENTED, HOST_VERIFIED (37 checks, ASan/UBSan clean). Not yet linked into RadioFoundry: HARDWARE_UNVERIFIED |
| Diagnostics CLI | `tools/diagnostics/m17kiss.py` | SIMULATION_VERIFIED |
| Tests | `tests/unit/test_kiss.c`, `tests/integration/test_kiss.py` | 18 pytest + C unit pass |

## 5. Known differences from other TNCs

- **m17rt.** It never sends the 0-byte loss frame. It sends received packets only on port 1, and it does not check the
  host CRC on stream frames. All three remain compatible with our host.
- **Mobilinkd TNC3/4 (`m17` branch, 2022).** Its stream frames are 24 bytes, and on RX the last two of 26 bytes are
  reserved plus a quality byte, not a CRC. BERT uses port 3. Our host parses 24-byte frames and treats CRC mismatches on
  RX as information only. Port 3 is passed through as a raw frame.
