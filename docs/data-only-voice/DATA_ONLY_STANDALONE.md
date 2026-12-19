<!-- SPDX-License-Identifier: MIT -->
# Standalone DATA ONLY (V5-V9)

## 1. Why DATA ONLY is host-only today (audit, exact)

1. **No firmware source or sink.** The radio relays host-built type-1 streams (KISS port 2, overlay 0002) and forwards
   received ones to the host; it never originates or consumes DATA ONLY by itself (`m17l_home_e3.c`: "DATA ONLY is the
   host's").
2. **No acknowledgement, fragmentation or retry in firmware.** APL (`apl.py`) is Python; DATA ONLY v1 has no id, no ACK.
3. **RAM only.** App flash storage is disabled; nothing may be persisted (and, per the RC2 decision, no voice).
4. **TX arming.** Host TX needs operator arming on the radio. A radio-originated transfer would use the operator's UI
   action instead; that firmware path does not exist.
5. **Hardware unverified**: no DATA ONLY stream has been through a DM32.

## 2. Design (what this session provides)

- **Wire formats are unchanged**: APL v1 and the DATA ONLY datagram. `datavoice/c/m17l_aplmin.[ch]` is a *bounded C
  subset* of the existing APL for the handheld, byte-compatible both ways with `m17link.apl.Endpoint` (tests send
  from Python to C and C to Python over a lossy duplicating simulated channel; the DATA ONLY framing is byte-identical to
  `bearer.stream_frame_payloads`).
- **Bounds**: no heap; one incoming reassembly slot of `APLM_MAX_MSG` (default 1024 B); one outgoing transfer that
  reads the caller's buffer without copying; <= 64 fragments (8-byte ACK bitmap); eight remembered completed messages for
  duplicate suppression; stack <= 112 B; kinds whitelisted (text, binary; files are not offered on the handheld);
  oversize/unknown kind -> a `REJECTED` ACK. A fragment arriving before fragment 0 is dropped and the bitmap makes the
  sender resend it. A new message replaces the single partial (counted). Partials expire after a TTL (600 s default).
- **What it does not do** (deliberately): schedule retries, expire messages, decide who retransmits, or touch the
  radio. That is the shared reliability layer (Session 1); see `reliability.py` for the contract and
  [INTEGRATION_CONTRACT.md](INTEGRATION_CONTRACT.md).
- **Payloads** (`dataonly/appmsg.py`, envelope `0xA1 app body`): extended text, position (VD location v1/format B body),
  telemetry, status, battery. Anything else is rejected with a reason; nothing reaches a UI unvalidated.
- **Routing**: the router keeps short text on the existing messenger path (SMS or VD packet) and sends reports as VD
  packets. Larger confirmed payloads use APL, over packet unless the model says stream wins.

## 3. Handheld experience (V9, `dataonly/standalone.py`)

One transfer in flight each way; no file browser; no storage. Screen lines in English and Hebrew, e.g.
`> 4Z1ABC pos - Sending 50%`, `Waiting for reply`, `Delivered`, `Failed: no reply`, `Refused by receiver`, `Cancelled`.
Incoming messages are routed by envelope to Messenger / position / telemetry / status / battery; unsupported payloads
increment a counter and show "Unsupported message type" (Hebrew: סוג הודעה לא נתמך). The operator can cancel the
outgoing transfer at any time before a final state (the caller also sends APL `CANCEL`). The last four finished
transfers are kept in RAM only. A UI-simulator screen was **not** built: the existing radio-UI simulator belongs to the
firmware session; the state/text model is ready for it (see integration request IR-S4-3).

## 4. Throughput

See MEASUREMENTS.md. Short version: gross 3200 bit/s; useful about 3.2 kbit/s for 1 KB at 0 % loss and 1.4 kbit/s at 2 %
frame loss; small messages 0.6-1.2 s each; the packet bearer beats the stream bearer from 400 B up.

## 5. Firmware integration path (proposal; not applied, not built)

1. Add `m17l_aplmin.c` to `firmware/apps/` behind `CONFIG_M17LINK_APLMIN` (default off; separate profile switch for
   independent validation). Code about 2.8 KB (x86 estimate), RAM about 1.3 KB with a shared receive buffer.
2. Hook the packet RX path (types RAW 0x00) into `aplm_rx_packet`, ACK out through the existing message TX adapter and
   its checks (central TX gate, TOT, RX-busy, the M17Link TX guard). The ACK is an operator-armed or "Send receipts"
   transmission exactly like VD acks today; **no new autonomous keying**.
3. Measure with `m17_stack` and the standard build matrix before any size claim.
4. Hand the reliability policy to Session 1's layer.
