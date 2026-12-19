# Reliable addressed messaging: the SDR interface (R-SDR-1 and R-TX-1)

Contract v1.4 (additive; v1.1 to v1.3 consumers are unchanged). Sources read: `docs/protocol/RELIABLE_MESSAGING.md` §2, §4 and §8 (PR #40, merged into develop;
the firmware side is experimental and unverified on a radio) and `gateway/docs/integration/RELIABLE_GATEWAY_SIDE.md` (PR #23, Gateway, not merged), the
Gateway's `RxFrame`/`TxFrame` (PR #23 `radio/base.py`, still unmerged). Evidence label for everything here: **SYNTHETIC / SIMULATION / HOST**. Nothing
was transmitted and nothing is verified on a radio.

## The rule

**The SDR layer is not a retry owner.** It reports what it heard, unchanged, and builds the samples it is asked to build, as a pure
function of its arguments. It never matches an ACK to a message, never keeps a timer, never queues, never repeats, never decides
that a message is delivered. A test pins the absence of such surfaces
(`test_the_sdr_layer_has_no_retry_or_scheduling_surface`). Retries belong to the Gateway (`reliable_owner = "gateway"`) or to the
radio's firmware (`"radio"`), and to nobody else.

## R-SDR-1: receive

| What the Gateway needs (PR #23 §1 item 9) | Where it is now |
|---|---|
| VD text with `ackreq` | `packet` event `vd_ack_requested`; `to_rx_frame_kwargs` → `RxFrame.ackreq` |
| the VD `DST` | event `vd_dst` (callsign, or `None` when the sender set no DST); when set, `RxFrame.dst` carries it (the LSF destination stays in the event as `dst`) |
| the wire id, unchanged | event `vd_id` → `RxFrame.vd_id` |
| the message's own CRC-16 | event `vd_crc` (the two bytes as sent, verified by the VD decoder) → `RxFrame.text_crc` |
| a standalone ACK (type 6) with its result | new event type **`ack`**: `src` (who acknowledges), `dst`, `vd_dst`, `wire_id` (the ACK's own id), `acked_id`, `result` (0/1/2, other values kept as received), `vd_crc`, `duplicate`, `kind` (`vd_packet` or `vd_stream`); `to_rx_frame_kwargs` → `RxFrame("ack", ack_for=acked_id, ack_result=result, vd_id=wire_id, text_crc=vd_crc, src, dst)` |
| a repeated text reaches the Gateway so that it can acknowledge it again | opt-in `ModemReceiver(vd_repeats="report")` (default `"suppress"` = unchanged behaviour): each copy heard in a **later transmission** is delivered with `vd_repeat=True`; a copy inside the same transmission (the 1600 route sends one twice) is still dropped; the key is source + id + type + **CRC**, so a restarted sender that reuses an id for another text is a new message |

Details that matter:

* `ack` events are never filtered by time or by what the Gateway sent: a **late** ACK, an ACK for an id nobody here sent and an ACK from a
  wrong station are all delivered. The Gateway's `acknowledged_wire` matches them (sender, id) and ignores the rest. Tested against
  the real Gateway code (`test_gateway_vgw_real.py`).
* `duplicate` on an ACK only says that the same (source, `acked_id`, result, CRC, VD DST) was heard before; the ACK is still delivered.
  A different result for the same id (a repeat acknowledged as "duplicate" after "ok") is not a duplicate.
* A corrupted ACK is never produced (VD CRC and body are checked; 40 noisy transmissions near the decoding limit gave no wrong
  field). An ACK that rides on a 1600 stream is parsed too; for that route the CRC reported is that of the canonical encoding.
* `to_rx_frame_kwargs(...)["signal"]` is a plain dict; the Gateway wraps it in its `SignalReport` (its own modem code does).
* The default receiver is unchanged: a text heard again within 10 minutes is dropped unless `vd_repeats="report"` is set. The Gateway
  enables it together with `messaging.reliable.enabled`; with it off, nothing changes.

## R-TX-1: transmit interface (samples only)

`modem_tx.vd_text_wire(text, wire_id, dst=…, ackreq=True)` and `vd_ack_wire(acked_id, result, dst=…, wire_id=None)` return the M17 RAW
packet payload (type byte `0x00` + VD message); `M17Transmitter.vd_text(src, dst, text, wire_id, ackreq=True)` and `.vd_ack(src, dst,
acked_id, result=0, wire_id=None)` return a `TxBurst` (the existing shaping, ramps and airtime limit apply).

* The Gateway chooses the wire id. **The same arguments give the same bytes and the same samples**, so a retry (the Gateway's decision)
  is byte-identical as the contract requires. Nothing is remembered between calls.
* Refused (`TxRefused`): wire id outside 1..65535; ACKREQ on a broadcast; text empty, over 80 bytes (plain SMS carries long text) or
  containing NUL; an ACK to a broadcast; ACK result not 0, 1 or 2.
* `burst.meta["retry_owner"] == "caller"` is set on purpose. Keying, the TX gate, listen before talk and the 400 ms ACK delay stay in
  the Gateway.

## Half-duplex

An ACK that arrives some 400 ms after the Gateway's own transmission is decoded after `discontinuity("tx")` (tested). How soon the
receiver is ready again after a transmission is bounded by the RX recovery of the single-Pluto bridge and is **not measured**
(PL-16); keep the contract's 6 s first wait.

## Tests

`sdr/tests/test_reliable_interface.py` (28, SDR only) and `sdr/tests/offline_integration/test_gateway_vgw_real.py` (5, run against the
Gateway's real `Gateway` simulator, `AckResponder`, `acknowledged_wire` and scheduler through `M17LINK_VGW_DIR`; skipped otherwise).

## Cross-check with the merged protocol contract (PR #40)

Read after PR #40 merged: the radio acknowledges as an **independent M17 packet** (VD type 6, `DST` = the sender, after 400 ms + id mod 4 x 100 ms)
or, as the fallback, on its next 1600 voice transmission; both routes are parsed here. The radio's own duplicate filter
(source + id + type + CRC, texts and statuses only, 10 minutes, 16 entries) does not filter ACKs, matching the SDR rule that an ACK is
always delivered (with an informational `duplicate` flag). A radio re-acknowledges a repeated text with result 1; the Gateway side of a
`vd_repeats="report"` receiver does the same. The one point the contract leaves to the sender, a random start id to avoid reuse after a
restart (§4), is the Gateway's. **Not verified:** that the real firmware's ACK, as transmitted by a radio and received through the
Pluto, decodes (no radio, no Pluto here); only SDR-generated ACKs and the reference encoder were exercised.
