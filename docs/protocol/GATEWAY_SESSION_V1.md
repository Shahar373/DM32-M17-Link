# Gateway session v1: device status over the KISS link

Status: experimental, post-RC1. Capability `DEVICE_STATUS` (bit 13), opcode `GET_DEVICE` (0x0A). Read only. Offered only by
a build with `CONFIG_M17LINK_ROLE=y` (profile `m17link-preview-reliable-roles`); every other build answers
`ERR_UNKNOWN_OPCODE` and does not set the bit. Part of the control extension in [KISS_INTERFACE.md](KISS_INTERFACE.md) (§2.7).

## 1. Rules

1. `GET_DEVICE` changes nothing: it sets no role, arms no TX, opens no stream and clears no counter.
2. A host never selects the role. The role is the operator's choice on the radio's own keys. Choosing a role does not
   authorize TX and does not override any gate; it drops any TX right that exists.
3. A field counts only if its valid bit is set. Otherwise it is UNKNOWN. A host must not show a default in its place.
4. Authorization is never restored by a reconnect, a role change or this record. It needs a new `TX_ARM_REQUEST` and the
   operator's yes on the radio.
5. One owner per job (see [RELIABLE_MESSAGING.md](RELIABLE_MESSAGING.md)): a host that declared the gateway role in
   `GET_INFO` owns receipts, so the radio shows the text and sends no ack.

## 2. Request and answer

**Request:** a control frame (SetHardware on port 0, `M17L` magic, control version 1), opcode `0x0A`, no arguments.

**Answer:** opcode `0x8A`, the record of section 3 as the result bytes.

**Errors** (the standard error frame `0xFF`, original opcode `0x0A`):

| Code | When | Host action |
|---|---|---|
| 1 `UNKNOWN_OPCODE` | the radio does not offer `DEVICE_STATUS` (the capability bit is off) or has no device source | Treat as "no device status"; never retry in a loop. Check bit 13 in `GET_INFO` first |
| 2 `BAD_LENGTH` | the request carried arguments | A host bug; the radio changed nothing |
| 4 `BUSY` | the radio has nothing to report yet (just started) | Ask again later; do not invent a record |

A timeout means the extension is not present (as for every control opcode). The request is idempotent and read only, so a host may repeat it.

## 3. Record (version 1), big-endian

The record grows only by appending. This radio writes **93 bytes**. A host reads what the length covers and treats every field beyond it as UNKNOWN.

| Offset | Size | Field | Meaning |
|---|---|---|---|
| 0 | 1 | version | 1. Any other value: refuse the whole record (section 5) |
| 1 | 2 | valid | bit 0 session, 1 channel, 2 last RX, 3 counters, 4 TX inhibit, 5 host role, 6 ownership block, 7 host packet, 8 receipt heard |
| 3 | 1 | role | 0 HANDHELD, 1 GATEWAY, 2 PC / TERMINAL |
| 4 | 1 | auth | 0 none, 1 asked, 2 armed, 3 inhibited, 4 no session |
| 5 | 1 | flags | bit 0 session, 1 held (a reception only), 2 channel busy, 3 RX active, 4 TX inhibit |
| 6 | 1 | host_role | what the host declared in `GET_INFO` (0 none, 1 gateway) |
| 7 | 4 | caps | the capability word this build offers |
| 11 | 6 | last_rx_src | base-40 source of the latest received LSF |
| 17 | 4 | last_rx_age_ms | `0xFFFFFFFF` if unknown |
| 21 | 4 x 5 | rx_lsf, rx_packets, rx_stream_frames, tx_packets, tx_streams | counters since power-up |
| 41 | 4 x 6 | err_ring_drops, err_untrusted, err_tx_rejected, err_tx_refused, err_stream_aborts, err_protocol | errors since power-up |
| 65 | 2 | role_switches | saturating |
| 67 | 2 | rights_dropped | TX rights dropped by a role change (saturating) |
| 69 | 1 | ack_owner | who acknowledges addressed messages now: 0 this radio, 1 the host (valid bit 6) |
| 70 | 1 | link | 0 disconnected, 1 connected, 2 degraded, 3 disconnected with RX held (valid bit 6) |
| 71 | 1 | link_why | bit 0 role and host declaration disagree, 1 TX inhibit, 2 Gateway role without a channel report (valid bit 6) |
| 72 | 2 | host_role_lost | sessions that had declared the gateway role and ended: receipts returned to the radio (saturating) |

| 74 | 1 | host_pkt_id | packet transaction counter of the latest packet the host sent through the radio (the `packet_id` of GET_STATUS) (valid bit 7) |
| 75 | 1 | host_pkt_result | its result, the `M17_TNC_RESULT_*` code: 8 PACKET_QUEUED (handed to the radio's TX pipeline, **not** "aired"), 6 REFUSED |
| 76 | 1 | host_pkt_refusal | `M17_TNC_REFUSE_*` when refused, else 0 |
| 77 | 1 | host_pkt_vd_type | the M17Link message type the packet carried (`0xD1` header, type byte); 0: not a VD message |
| 78 | 2 | host_pkt_vd_id | the message id the packet carried: the id the **host** assigned, copied from the wire, never renumbered |
| 80 | 1 | rxack_result | result byte of the latest receipt (VD ack, type 6) addressed to this radio's station: 0 ok, 1 dup, 2 rejected; `0xFF` none (valid bit 8) |
| 81 | 2 | rxack_id | the message id that receipt acknowledges |
| 83 | 6 | rxack_src | base-40 source of the station that sent the receipt |
| 89 | 4 | rxack_age_ms | age of that receipt; `0xFFFFFFFF` if none |

Bytes 0-68 are the first record, 69-73 the ownership block, 74-92 the message identity block. A radio from before the ownership block sends 69 bytes, one from before the identity block 74. The identity block is read-only evidence: it carries no control, and it never reports "aired" or "delivered" (only a receipt does, and only for the message it names).

### Golden vectors (checked byte for byte by `tests/unit/test_m17link_role.c` and `tests/sdk/test_gwsession.py`)

Full record (93 bytes): gateway role, armed, session, busy and receiving, host role 1, caps 0x1B7F, last RX source 0xA1B2C3D4 2.5 s ago, counters 1-5, errors 6-11, 3 switches, 2 rights dropped, host owns receipts, degraded (mismatch and inhibit), 5 sessions lost, the latest host packet was packet 7, queued, a VD message of type 1 with id 0x1234, and a receipt for 0x1234 (DUP) from 0xAABBCCDDEEFF was heard 800 ms ago:

`0101ff01020d0100001b7f0000a1b2c3d4000009c40000000100000002000000030000000400000005000000060000000700000008000000090000000a0000000b000300020102030005070800011234011234aabbccddeeff00000320`

The record of a radio from before the identity block (74 bytes; valid bits 7 and 8 clear, identity UNKNOWN):

`01007f01020d0100001b7f0000a1b2c3d4000009c40000000100000002000000030000000400000005000000060000000700000008000000090000000a0000000b000300020102030005`

The first record only (what an older radio sends, 69 bytes; ownership fields UNKNOWN):

`01007f01020d0100001b7f0000a1b2c3d4000009c40000000100000002000000030000000400000005000000060000000700000008000000090000000a0000000b00030002`

## 4. Capability bit

`DEVICE_STATUS` is bit 13 of the `GET_INFO` capability word. Set means: this radio answers `GET_DEVICE` with a version-1 record, read only. Clear means: it answers `UNKNOWN_OPCODE` and the host must not rely on any field. The bit says nothing about which fields are valid: that is the `valid` word of each record. Bits 0-12 and 15 keep their meaning (RX/TX, BERT, voice, status extension, quick replies, gateway metadata 10, session hold 11, reliable 12, simulation 15). Bit 14 is unassigned.

## 5. Version compatibility and unknown values

| Rule | Detail |
|---|---|
| Version byte | A host accepts version 1 only. A different byte means a different record: refuse it, show UNKNOWN, do not guess |
| Longer record, same version | Fields are only appended. A host reads the offsets it knows and ignores the rest |
| Shorter record | Fields past its end are UNKNOWN. An older radio sends 69 or 74 bytes |
| Valid bits | A field counts only if its valid bit is set. A clear bit means UNKNOWN even if the bytes are zero. Unknown valid bits are ignored |
| Unsupported field | The radio clears the valid bit and writes zero (or `0xFFFFFFFF` for an age). A host never shows the zero |
| Unknown enum value | An unknown `role`, `auth`, `link` or `ack_owner` value is shown as UNKNOWN, never mapped to the nearest known one |
| New meaning | Gets a new offset or a new valid bit, never a changed meaning of an old field |
| Authorization | Only `auth == 2` (armed) is authorization, and it is information: it never grants anything. An unknown value is not authorization |

## 4. Safe handling (what the radio does, what a host sees)

| Event | Radio | Host sees |
|---|---|---|
| Host disconnects, crashes, Pi reboots, cable removed | session ends after 30 s of silence; TX rights end | `session` false, auth no session |
| Host returns | a new session opens; nothing is armed | auth none or asked, never armed |
| Role changed during a session | stream aborted, rights dropped, nothing armed | `role_switches` and `rights_dropped` grow |
| Local PTT | the radio's own PTT keeps priority; a host stream is aborted | `err_stream_aborts` grows |
| Operator disarms, channel or callsign changes | rights end (existing rule) | auth none |

There is no push notice of a disconnect: the radio reports session state when asked, and a host detects absence itself.

## 5. Capability matrix

EXISTS: already in firmware before this protocol. NEW: added by `GET_DEVICE`. UNAVAILABLE: no genuine source; reported UNKNOWN or not at all.

| Interface requested | State | Where |
|---|---|---|
| Device role reporting | NEW | `role`, `role_switches` |
| Receipt ownership (one acknowledger) | NEW | `ack_owner`, `host_role_lost` |
| Link state and why | NEW | `link`, `link_why` |
| Host message identity (wire id) of the latest host packet | NEW | `host_pkt_vd_id`, `host_pkt_vd_type`, `host_pkt_result` |
| Receipt for a message (ack id, result, from whom) | NEW (latest only) | `rxack_*`; the full stream of receipts is the `RX` data frames |
| Firmware version and capability discovery | EXISTS | `GET_INFO` (also `caps` here) |
| Channel busy / RX active | EXISTS (F1), repeated here | status extension §2.1/§2.4, `flags` |
| Reliable message ownership | EXISTS | §2.6, `host_role` |
| Received message metadata | EXISTS (F3) | `RX_META`, GATEWAY_META bit 10 |
| Last received station | NEW | `last_rx_src`, `last_rx_age_ms` |
| Voice stream availability | EXISTS | capability bits (RX stream, voice codecs), session hold bit 11 |
| GPS / position metadata | EXISTS (F2) | location VD packets; the radio's own GPS fix is not reported over KISS (UNAVAILABLE) |
| RSSI and signal quality | EXISTS per reception only | `RX_META`; no live value (UNAVAILABLE) |
| Session health and disconnect reporting | NEW (pull) | `session`, `held`, `rights_dropped`, errors; push notice UNAVAILABLE |
| Authorization state | NEW | `auth` |
| Immediate ack (F7) | NOT IMPLEMENTED | request only |

## 6. Host simulation

`m17link.tnc_sim.SimulatedTNC(SimConfig(device_status=True, session_timeout_s=30))` answers `GET_DEVICE` and models the
rules above (`set_role`, `hear`, silence timeout). `m17link.gwsession.parse_record` and `KissClient.get_device_status()`
are the host side. Nothing here transmits or touches a radio.

## 7. Not verified

HARDWARE: nothing. The record is checked on the host (C unit test, firmware port compiled against a fake radio, SDK
simulation). Real UART behavior, Pi reboot timing and local PTT with an open session are not verified.
