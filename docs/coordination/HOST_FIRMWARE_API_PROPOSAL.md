# Host ⇄ firmware API: how the host uses it (Session 1)

Session 2 owns the firmware side and its document, `docs/coordination/FIRMWARE_API_PROPOSAL.md` on
`claude/gracious-curie-y7kgt7`. This file is the host's half. It covers what the SDK, the simulator and Studio read,
how they treat fields that are missing or unknown, and which firmware versions they accept. It replaces the CR-003..006
proposals in `docs/development/PHASE8_COORDINATION.md`. Session 2 implemented them as status extension v2 (firmware
milestone fef59f1, branch head 19f4c10).

Nothing here is hardware-verified. Each statement is checked against the firmware's own C code, compiled on the host
(see "Conformance" below), or against the simulator.

## 1. Version negotiation

The host needs no handshake. It reads what each answer carries.

| GET_STATUS answer | Host reads | Completion of a stream (CR-005) |
|---|---|---|
| 27 bytes (base firmware, KISS control v1) | v1 fields only. `tx_inhibit`, `zero_fill`, `channel_can` and the rest are `None` ("not reported") | **estimated**: air time from the frame count, plus the v1 counters (`tx_refused`, `underruns`, `dropped_host_frames`) compared before and after |
| 27 + 12 bytes, ext version 1 (Session 1's first proposal; only the simulator speaks it) | + flags, `zero_fill`, `tx_completed`, `channel_can`, `last_refusal` | `tx_completed` +1 → confirmed |
| 27 + 17 bytes, ext version 2 (the firmware) | + `last_result`, `result_seq`, `queued`, `capacity`, `valid` | `result_seq` moved and `on_air` = 0 → `last_result` decides (§3) |
| longer, or a higher version | the known prefix; extra bytes are ignored | as for the highest known version |

GET_INFO: if the answer carries `info_ext_version` ≥ 1, the host takes `channel_can` and the radio's own address from
it. If not, the CAN the caller chose stays.

Code: `m17link.kiss.parse_status`, `kiss.TncInfo.unpack`, `bearer.M17StreamBearer._await_completion`.

## 2. Unknown is never shown as a value

| Field | Unknown when | The host shows |
|---|---|---|
| `zero_fill` | 0xFFFFFFFF, or `valid` lacks 0x01 | `None`; the bearer skips it when it compares counters |
| `tx_inhibit` | `valid` lacks 0x08 (e.g. TNC without a radio service, `valid` = 0) | `None`. Studio: "not reported by the radio (status v2, valid bit clear)" |
| `queued`, `capacity` | 0xFF, or `valid` lacks 0x04 | `None` |
| `channel_busy`, `rx_active` | `valid` lacks 0x20 (no firmware sets it yet) | `None` |
| `channel_can` | 0xFF | `None`; DATA ONLY keeps the caller's CAN |
| `on_air_radio` | `valid` lacks 0x02 | `False`. A completion then reads "estimated (the radio reports no end)" and is never "confirmed" |
| `last_refusal` | always reported (the TNC itself refuses with 1, 7, 11) | `radio_refusals` = `valid` & 0x10 says whether the radio's own reasons (2, 6, 10) can appear too |

Studio labels each status value with its source ("radio reports", "not reported by this firmware", "valid bit
clear"). That is Session 2's request S1-7.

## 3. Completing a stream with v2

```
before:  wait until neither stream_active nor on_air          (else BearerError "still on air", no TX attempted)
         seq0 = result_seq
send:    LSF, frames, EOS
after:   poll GET_STATUS until on_air = 0 and seq_advanced(seq0, result_seq) > 0
           SENT (1)            -> confirmed
           HANDED_OFF (9)      -> estimated (the radio reports no end); only after the computed air end
           SENT_ZERO_FILL (2)  -> error: the radio filled frames the host did not send (data corrupt on air)
           ABORTED (3), UNDERRUN (4), MAX_TIME (5), REFUSED (6), RADIO_ENDED (7) -> error with the reason
         deadline reached, on_air = 0 and the seq never moved -> error "status went stale"
         a counter went backwards (radio restarted)            -> completion "unknown", error "restarted"
```

`result_seq` is a u8 that wraps. `seq_advanced(old, new) = (new - old) & 0xFF`. The bearer polls every 50 ms and a
transmission takes ≥ 120 ms, so 256 results cannot pass between two polls.

A full packet queue (refusal 11) bumps `result_seq` without changing `last_result`. The stream bearer does not handle
this case: with Studio's shared connection, the stream holds the TX lease (CR-007), so no packet can be queued while
it runs. A host that sends packets and streams without the lease could take such a bump for its stream's result.
That gap is open and is listed in §7.

## 4. DATA ONLY CAN (Q-2)

The radio's `channel_can` is authoritative. `DataOnly(client, own, can=None)` asks GET_INFO when it opens. If the radio
reports a CAN, that CAN is used, and if the caller asked for another one, `can_note` says so ("CAN 3 replaced by the
radio's channel CAN 5"). Studio and the file session write that note to the log. Without the GET_INFO extension, the
caller's CAN (default 0) stays. The firmware refuses any other CAN with 10.

## 5. Simulator alignment (S1-5, S1-6)

`m17link.peer_sim` answers like the firmware when `RadioConfig.ext_status=True` (status v2 by default):

| Firmware behaviour | Simulator |
|---|---|
| TX inhibit: arming is allowed, each TX is refused with 2 | same (arming no longer blocked by inhibit) |
| Refusal order 8, 1, 5, 2, 4, 6, 10, 3 | same |
| Encrypted LSF refused with 6 | same |
| LSF while the last stream still drains refused with 7 | same |
| CAN other than the channel's refused with 10 | same |
| Packet queue full: refusal 11, seq bump, result unchanged | same |
| Watchdog: 20 ms poll, so an underrun is seen after 80–100 ms | same (`watchdog_poll_s` = 0.020) |
| Results 1/2/3/4/5/6/7/8 | same; 9 (handed off) only from the TNC-only build, which the simulator does not model |

Studio's DATA ONLY tab can simulate either the base firmware (status v1, the default, because the branch Session 1
builds on has no v2 yet) or "TNC status v2 (Session 2)".

## 6. Conformance (cross-layer, real firmware bytes)

`tools/crosscheck/firmware_status_vectors.c` compiles Session 2's real `m17_tnc.c` (fetched with `git show`; not
copied into this branch) with a fake radio. It drives scenarios through the real KISS command handler and records each
GET_STATUS answer byte for byte. `tools/crosscheck/firmware_status_vectors.py --ref origin/claude/gracious-curie-y7kgt7`
writes `tests/fixtures/firmware_status_v2.json` (24 vectors at 19f4c10).

`tests/sdk/test_firmware_status_conformance.py` checks that:
- the SDK parses each vector as the firmware means it;
- `pack_status_ext` (used by the simulator) writes the same bytes as the firmware;
- the bearer's completion logic reaches the right outcome when the vectors are replayed;
- the simulator behaves as listed in §5.

Run the vector generator again after any change to `m17_tnc.c`. A changed byte fails the tests.

## 7. Still open (host side waits for these)

| Item | Owner | Host today |
|---|---|---|
| Quick-reply sync over the host link (S2-3), and limits raised to 48 B × 12 (S2-2) | Session 2 | Studio edits and saves the `m17link.quick_replies` v1 document and checks it against the firmware's 24 B × 8. It sends nothing |
| `channel_busy` / `rx_active` (valid 0x20) | Session 2 | the bearer listens before it talks using RX activity it sees itself, not the radio's flag |
| A completion that tells a queue-full bump from the stream's own result without the TX lease (e.g. a result tag per transmission) | Session 2 (proposal) / Session 1 | the TX lease rules the case out in Studio |
| Per-transmission overhead on real hardware (key-up, TX/RX switching) | Shahar (H-ADAPT) | the adaptive transport policy stays experimental; the operator picks stream or packet by hand |
