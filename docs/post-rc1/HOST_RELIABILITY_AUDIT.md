# Host reliability audit: message identity, receipts, one retry owner, one ACK owner

Scope: the firmware/SDK boundary for reliable messaging when a Gateway host (the Raspberry Pi, `gateway/vgw`) sits between the
radio and the network. Sources: the G-5 finding of the composite acceptance report (PR #44), the DM32 backend of the Gateway
(PR #23), the reliable-messaging overlay (PR #45), the Python SDK (`host/sdk/python/m17link/messenger.py`) and this branch.
Results are labelled HOST or SIMULATION. Nothing here is HARDWARE.

## 1. The boundary today

| Question | Answer | Where |
|---|---|---|
| Who assigns the wire id of an outgoing message? | The sender of the VD message. The SDK (`messenger.py`, `_wire()`) assigns it before the frame leaves the host, and keeps it as the key of the message. The radio's own app assigns ids for messages it originates | SDK, `m17l_msgr.c` |
| Does the radio renumber a host's message? | No. A host VD packet is passed to the TX pipeline as given | `m17_tnc.c` |
| Who retries? | The originator of the message. A host-originated message is retried by the host (`messenger.py`); a radio-originated one by the radio (`m17l_msgr.c`). Neither retries the other's | one retry owner per message |
| Who acknowledges an addressed message that is received? | The *ACK owner*: the Gateway host while a session has declared the gateway role, otherwise the radio. `m17l_port_host_role()` returns the declared role only while the session is open, so the duty returns to the radio by itself when the session ends | `m17link_port.c`, `m17l_msgr.c` |
| What does the host learn about its own send? | `PACKET_QUEUED` or `REFUSED` with the refusal code (GET_STATUS extension v3). **Missing until this branch:** which message the result belongs to | this branch adds it |
| What does the host learn about a receipt? | The receipt arrives as a normal received packet (type 6) and the host matches it by wire id and peer (SDK). **Missing until this branch:** the radio's view of the latest receipt for its own station, usable after a host restart | this branch adds it |

## 2. Gaps found

1. **No identity with the TX result.** `packet_id` counts packets but cannot be tied to a VD message id. A host that sends two
   messages and sees one REFUSED cannot say which one. *Closed here:* `host_pkt_vd_type`, `host_pkt_vd_id` next to
   `host_pkt_id`, `host_pkt_result`, `host_pkt_refusal` (GET_DEVICE bytes 74-79). Only the latest packet is reported, so a host
   that needs a result per message sends one, then reads, as the existing GET_STATUS rule already requires.
2. **No receipt evidence on the radio.** After a host restart there is no record of the latest receipt heard for this station.
   *Closed here:* `rxack_*` (bytes 80-92): acked id, result (ok / dup / rejected), sender, age. Only receipts whose LSF
   destination is this radio's station and whose CRC checks are reported.
3. **G-5 (Gateway side, not firmware).** `gateway/vgw/.../radio/dm32` does not read capability bit 12 (RELIABLE) and does not
   declare the gateway role in `GET_INFO`, so the radio keeps acknowledging while the Gateway also acknowledges (two ACK
   owners) and the Gateway reports `reliable_owner = none`. PR #45 answers the firmware half. The fix belongs to the Gateway
   repository area and is **not** made in this branch.
4. **Host session loss.** Before this branch the loss was silent. Now the radio returns the ACK duty on its own (session end),
   and `host_role_lost` in GET_DEVICE counts the sessions that ended while declaring the gateway role, so a returning
   Gateway can see that the radio acknowledged in the gap.
5. **Immediate ack (F7)** is still a request only. A receipt is a message, sent after the inbox accepted the message; no
   change here.

## 3. Ownership transitions

| Transition | Retry owner | ACK owner | What the radio does | Evidence |
|---|---|---|---|---|
| Local app sends | radio | the peer | repeats, then gives up and tells the operator | `m17l_msgr.c` (existing) |
| Host sends through the radio | host | the peer | forwards the packet, reports PACKET_QUEUED or REFUSED with the message id | this branch |
| Message for this station, no gateway session | n/a (the sender retries) | radio | stores, acknowledges | existing |
| Gateway session declares the gateway role | n/a | host | stores nothing extra, does not acknowledge, forwards the packet | existing, `ack_owner` in GET_DEVICE |
| Message arrives, host session ends before the ACK | the sender repeats | radio, from the session end | acknowledges the repeat as DUP, inbox once | test `test_host_owner_leaves_midflight` |
| Host returns without declaring the role | n/a | radio | nothing changes: it does not get the duty back by itself | test section 15 |
| Role selection on the radio changes | unchanged | unchanged | grants no TX right, drops existing rights | `m17link_role.c` |
| Operator cancels a message on the radio | radio | unchanged | no automatic resend after a restart (existing rule) | existing |

A message the host has already sent is never retried by the radio, and a message in flight is never acknowledged by two
parties: the owner switches only at a session boundary, and a repeat that crosses the switch gets one DUP ack.

## 4. Compatibility with older firmware

| Radio | Host reads | Result |
|---|---|---|
| RC1 or earlier (no GET_DEVICE, cap bit 13 clear) | `GET_INFO` caps | the host must not send GET_DEVICE; it keeps its own bookkeeping by wire id (the SDK does) |
| GET_DEVICE of 69 bytes | core record | ownership and identity UNKNOWN |
| GET_DEVICE of 74 bytes | core + ownership | identity UNKNOWN (valid bits 7 and 8 clear) |
| GET_DEVICE of 93 bytes (this branch) | everything | |
| A newer record (longer, version 1) | known offsets | extra bytes ignored |

A host must treat UNKNOWN as "no information", never as "no message was sent" or "no receipt arrived".

## 5. Gateway-side actions (G-5), for the Gateway owner

1. Read capability bit 12 and bit 13 from `GET_INFO`; use bit 12 to set `reliable_owner = radio | host`.
2. Declare the gateway role in the `GET_INFO` argument (needs bit 10) only when the Gateway really acknowledges.
3. Poll GET_DEVICE (read only) after a reconnect: if `host_role_lost` grew, the radio acknowledged while the host was away.
4. Use `last_host_packet.vd_id` to attribute a refusal to the message that caused it; use `last_receipt` only as a cross-check,
   never as the delivery proof for a different message.

## 6. Verification

| Check | Label |
|---|---|
| `tests/unit/test_m17link_role.c`: golden 93/74/69-byte records, receipt for this station reported, bad CRC and foreign receipt ignored | HOST |
| `tests/unit/test_tnc.c`: a VD packet reports its type and id with the packet result; a non-VD packet reports none | HOST |
| `tests/sdk/test_gwsession.py`: same vector, older-radio forms, refused and queued identity in the simulated TNC | SIMULATION |
| Real radio, real Gateway, real air | **not verified** |

## 7. Not done

- A per-message result history (only the latest packet is reported).
- Gateway code changes (G-5 items above).
- Reporting "aired": the radio reports the hand-over to its TX pipeline, as before.
