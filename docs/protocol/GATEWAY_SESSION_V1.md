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

Request: control frame, opcode 0x0A, no arguments (an argument is `ERR_BAD_LENGTH`). Answer: opcode 0x8A, the 69-byte
record below. `ERR_BUSY` if the radio has nothing to report yet. A parser reads a record longer than 69 bytes as v1 (later
fields are additive); a different version byte is refused, not guessed.

## 3. Record, big-endian

| Offset | Size | Field | Meaning |
|---|---|---|---|
| 0 | 1 | version | 1 |
| 1 | 2 | valid | bit 0 session, 1 channel, 2 last RX, 3 counters, 4 TX inhibit, 5 host role |
| 3 | 1 | role | 0 HANDHELD, 1 GATEWAY, 2 PC / TERMINAL |
| 4 | 1 | auth | 0 none, 1 asked, 2 armed, 3 inhibited, 4 no session |
| 5 | 1 | flags | bit 0 session, 1 held (reception only), 2 channel busy, 3 RX active, 4 TX inhibit |
| 6 | 1 | host_role | what the host declared in `GET_INFO` (0 none) |
| 7 | 4 | caps | the capability word this build offers |
| 11 | 6 | last_rx_src | base-40 source of the latest received LSF |
| 17 | 4 | last_rx_age_ms | `0xFFFFFFFF` if unknown |
| 21 | 4 x 5 | rx_lsf, rx_packets, rx_stream_frames, tx_packets, tx_streams | counters |
| 41 | 4 x 6 | err_ring_drops, err_untrusted, err_tx_rejected, err_tx_refused, err_stream_aborts, err_protocol | errors |
| 65 | 2 | role_switches | saturating |
| 67 | 2 | rights_dropped | TX rights dropped by a role change (saturating) |

Golden vector (checked byte for byte by `tests/unit/test_m17link_role.c` and `tests/sdk/test_gwsession.py`):
`01003f01020d0100001b7f0000a1b2c3d4000009c40000000100000002000000030000000400000005000000060000000700000008000000090000000a0000000b00030002`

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
