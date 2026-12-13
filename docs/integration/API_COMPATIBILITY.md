<!-- SPDX-License-Identifier: MIT -->
# API compatibility: firmware TNC, SDK, Studio, simulator

The binary contract is [KISS_INTERFACE.md](../protocol/KISS_INTERFACE.md). The firmware side is
`firmware/host_interface/m17_tnc.c`, the host side `host/sdk/python/m17link/` (`kiss.py`, `client.py`, `bearer.py`).
The fixtures in `tests/fixtures/` are generated from the **integrated** C (`tools/crosscheck/firmware_status_vectors.py`,
provenance recorded in the fixture and checked by `test_fixture_provenance_is_recorded`). No stale fixture is used.

## Capability bits and opcodes

| Item | Value | Firmware | SDK | Simulator |
|---|---|---|---|---|
| Status extension (CR-003..006) | capability bit 8 | yes | `kiss.CAP_STATUS_EXT` | `tnc_sim`, `peer_sim` |
| GET_STATUS extension version | 3 (24 B; bytes 0..16 = v2) | yes | `parse_status` reads v1, v2, v3 | v3 by default, v2 on request |
| Quick replies (Phase 9.5) | capability bit 9; `QR_GET` 0x08, `QR_SET` 0x09 | yes | `quick_replies_get`/`_set` | `peer_sim` |
| SIMULATION marker | capability bit 15 | never set by the firmware | `kiss.CAP_SIMULATION` | always set |
| Channel activity (S2-C) | `valid` 0x20 | **not set** (see below) | treated as unknown | not modeled |

The constants are defined once in `host/kiss/include/m17link/kiss.h`; `test_protocol_ids_match_the_firmware_header` and
the cross-check tool compare the Python constants with the header.

## Change requests

| CR | Subject | Status | Evidence |
|---|---|---|---|
| CR-001 | Absolute-deadline stream pacing | HOST_VERIFIED | `tests/sdk/test_pacing_cr001.py` (jitter, coarse timers, stalls, bounded catch-up, injected clock) |
| CR-002 | Cancellation through OP_ABORT | HOST_VERIFIED | `test_cr002_cr005.py` (before TX, during the stream, during drain, with a queued transfer, legacy TNC) |
| CR-003 | Zero-fill telemetry | HOST_VERIFIED | firmware fixture fields, `test_v2_status_fields_decode_as_the_firmware_wrote_them` |
| CR-004 | TX inhibit reporting | HOST_VERIFIED | `test_tx_inhibit_flag_and_stream_active_vs_on_air`, radio UI line "TX inhibit" (overlay 0300) |
| CR-005 | Reliable completion | HOST_VERIFIED | `test_completion_waits_for_on_air_0_and_a_new_result_seq`, stale status, restart, handed-off cases |
| CR-006 | Active channel CAN | HOST_VERIFIED | `test_v2_info_reports_channel_can_and_own_address`, DATA ONLY takes the radio's CAN |
| CR-007 | Shared desktop connection | HOST_VERIFIED | `test_shared_connection.py` (one port, lease, reconnect, no swapped answers, stress) |

None of these is HARDWARE_VERIFIED: no radio was connected in this phase.

## Checklist from the brief (9.3)

| Case | Test |
|---|---|
| Legacy v1 firmware | `test_legacy_v1_firmware_answers_are_v1_and_parse_without_extension_keys`, `test_end_to_end_on_v2_sim_and_on_legacy_sim` |
| Extended v2 / v3 | `test_v2_status_fields_decode_*`, `test_v3_keeps_every_v2_byte_so_a_v2_reader_is_unaffected` |
| Unsupported fields, validity flags, sentinels | `test_unknown_fields_are_none_when_the_radio_reports_nothing` |
| Short and extended responses | `test_status_parser_is_backward_compatible`, `test_info_extension_round_trip_and_legacy` |
| Sequence wraparound | `test_sequence_wraparound`, `test_v3_stream_id_wraps` |
| Radio restart, stale status | `test_radio_restart_during_the_transfer_is_reported`, `test_stale_status_is_not_taken_for_a_result` |
| TX refusal | `test_rejected_and_damaged_transmissions_are_errors`, refusal codes 2, 6, 7, 10 in the simulator tests |
| Stream drain, early LSF | `test_a_new_stream_waits_for_the_previous_one_to_leave_the_air`, `test_sim_early_stream_is_refused_with_7_then_sent_reported` |
| Queue saturation | `test_v3_queue_full_during_the_stream_is_reported_as_damage_of_that_stream`, `test_v3_a_queue_full_bump_is_never_a_completion` |
| Cancellation | `test_cr002_cr005.py` |
| Disconnect and reconnect | `test_disconnect_during_a_transfer_fails_it_and_stops_the_worker`, `test_reconnect_keeps_every_user` |

## S2-B: transaction-safe result ownership (fixed)

Before: one `last_result`/`result_seq` pair served streams and packets. A packet's result or refusal, or a stream
frame refused because the radio's queue was full, could be read by the bearer as the stream's own result. The
firmware fixture `v3_owner` reproduces both cases on the TNC's real bytes.

After (`cf80e4e`, extension v3): seven bytes are appended. `stream_id` counts the LSFs the TNC handled (accepted or
refused). `stream_result` stays NONE until that stream ends. `stream_refusal` and `stream_drops` (queue-full frames,
never a result) follow, then `packet_id`, `packet_result` and `packet_refusal`. A second LSF refused while a stream is on
air opens no transaction. The bearer accepts a stream result only for its own `stream_id` (exactly +1) and reports a
foreign transaction as unknown. Bytes 0..16 keep their v2 meaning, so a v2 host is unaffected. Studio's TX lock no
longer carries the correctness: the firmware's bytes do. Tests: `test_tnc.c` `test_result_ownership` (34 checks)
and the six `test_v3_*` conformance tests, including `test_v2_reader_misattributes_the_same_sequence` as the
regression record.

## S2-C: channel activity (reviewed, not implemented)

The TNC can report `channel_busy` and `rx_active` under `valid` 0x20. The DM32 binding (`m17link_rf.c`) does not set
it. The only signals available on the M17 path are the squelch state and RSSI. Their threshold on this radio's M17
receive path is unmeasured, so a "busy" bit now could tell a host the channel is free when it is not, or the
opposite. The bit stays clear and hosts treat channel activity as unknown (the bearer listens with the frames it has
seen itself). Implementing it needs a hardware measurement of squelch and RSSI behavior on M17 channels first
(KNOWN_ISSUES.md).

## Quick reply sync (Phase 9.5)

- Discovery: capability bit 9. Firmware without it answers `ERR_UNKNOWN_OPCODE`; the SDK and Studio say "cannot
  exchange quick replies" and change nothing.
- Format: record `m17link.quick_replies` v1 ('QR', version, count, max_bytes, slots, entries {id, len, text},
  CRC-16/CCITT-FALSE), byte-identical between the C encoder, `host/sdk/python/m17link/quick_replies.py` and
  `tools/quick_replies.py` (fixed test vector).
- `QR_SET` is checked whole in the host task (UTF-8, count, byte length, ids, CRC) before anything changes. It is
  applied by the UI task on its next tick, all or nothing. `QR_GET` returns the sequence and status of the last SET,
  so the SDK reads back and compares. There are no partial writes.
- **Volatile:** the list lives in RAM. Nothing is written to flash (no unverified flash area is touched), the
  PERSISTENT flag is 0, and a power cycle restores the defaults. Studio says so after every write.
- Limits come from the radio: 24 B × 8 (standard) or 48 B × 12 (`m17link-msg-long`).

## Message capacities (Phase 9.4)

| Capacity | Standard | `m17link-msg-long` (experimental) |
|---|---|---|
| Local store per message (`M17L_MSGR_TEXT`) | 80 B | 160 B |
| VD text (with receipt) | 80 B | 80 B: the protocol is unchanged |
| M17 SMS (no receipt) | up to the store | up to the store |
| Quick replies | 8 × 24 B | 12 × 48 B |
| Desktop transfer (Studio Messenger, files) | its own fragmentation | unchanged |

A larger local buffer does not raise the VD capacity. A text over 80 bytes goes as an M17 SMS only when the caller
chose it (`M17L_SEND_NO_RECEIPT_OK`); the radio asks for a second press and says that the route has no delivery
receipt. A requested receipt is never dropped silently. Received messages longer than the store keep valid UTF-8 and
carry `F_CUT`; SMS-route messages carry `F_LONG`. Tests at 1, 24, 48, 79, 80, 81, 159, 160 and 161 bytes with
multibyte characters on every boundary (`test_phase9_sizes`, both builds).

## DATA ONLY

DATA ONLY is a host transfer capability over the KISS link (Studio and SDK). It is not a radio mode, and the radio
does not list it as one.
