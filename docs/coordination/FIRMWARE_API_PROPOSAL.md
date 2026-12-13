<!-- SPDX-License-Identifier: MIT -->
# Firmware API for Sessions 1 and 3 (Session 2 proposal)

What the firmware offers the desktop (Session 1) and the radio menus (Session 3), and what it will not invent.
Everything here is additive and versioned: old hosts and old images keep working.

## 1. KISS control extension: TNC status (implemented: CR-003..006)

Specification: [KISS_INTERFACE.md](../protocol/KISS_INTERFACE.md) section 2.1. Summary:

- Capability bit 8 `STATUS_EXT` in GET_INFO. Without it the answers are byte-identical to v1.
- GET_INFO appends `info_ext_version` 1, `channel_can`, own address (6 bytes).
- GET_STATUS appends 17 bytes (`status_ext_version` 2). Bytes 0..11 are Session 1's proposed layout (its
  `kiss.parse_status` reads them unchanged); bytes 12..16 add `last_result`, `result_seq`, `queued`, `capacity`,
  `valid`.
- `valid` says which radio-side fields the radio filled. A field the radio does not report is "unknown"
  (0xFF / 0xFFFFFFFF), never a made-up zero.

| CR | Field | Firmware source | Status |
|---|---|---|---|
| CR-003 | `zero_fill` | `radio_m17` host ring: frames replaced by zeros | BUILD + HOST verified |
| CR-004 | `tx_inhibit` flag, refusal 2 | settings TX inhibit, RX-only channel or build | BUILD + HOST verified |
| CR-005 | `on_air`, `last_result`, `result_seq`, `tx_completed`, `last_refusal` | TNC drain tracking + radio's host stream state | BUILD + HOST verified |
| CR-006 | `channel_can` (GET_INFO and GET_STATUS) | the selected channel's CAN | BUILD + HOST verified |

Not offered (no source in the firmware): `channel_busy`, `rx_active` (flags reserved, `valid` bit 0x20 stays 0).

Host rule for completion: after the EOS frame, wait until `on_air` = 0 and `result_seq` changed, then read
`last_result`. Do not start the next stream before that; the TNC refuses it with 7.

Reader: `tools/diagnostics/tnc_status.py` (read only).

## 2. Link quality (implemented in cycle 2; see LINK_QUALITY_BACKEND.md)

| Metric | Available | Where | Note |
|---|---|---|---|
| Frames, frames that failed, LICH failures, frame-number gaps | yes | `m17l_rf_lq()`, debug link `health` keys `lq.*` | saturating; statistics freeze at 65,535 frames |
| Coded bits the Viterbi decoder corrected | yes | same | **not a BER and not SNR**: a decoder measurement (272 coded payload bits per stream frame) |
| RSSI (last, min, max, average per transmission and per station) | yes | same | from the radio's RSSI reading, not calibrated; **no distance** |
| Last heard, per station (8 stations, oldest replaced) | yes | `m17l_lq_heard`, `m17l_lq_station` | time since, not a clock time |
| SNR, link margin, distance, a "quality score" | **no** | | will not be invented |

A field the radio did not measure reads `M17L_LQ_RSSI_NONE` / 0 with a clear flag: the readers never fill a gap with a
guess.

## 3. Debug link (diagnostics, Session 2 range)

| Section | Number | Profile | Keys |
|---|---|---|---|
| `m17_c16` | 47 | `m17link-c1a*` (CONFIG_TASK_CPU) | 1600 bench breakdown, see CODEC2_PERFORMANCE_AUDIT.md |

## 4. Firmware hooks Session 3 may call (radio menus)

| Function | Header | Meaning |
|---|---|---|
| `radio_m17_host_stream_busy()` | `core/radio/radio_m17.h` (overlay 0101) | a host stream is open or still on air |
| `radio_m17_host_stream_queued()` | same | frames waiting in the host ring |

A menu may show these; it must not change the TX authorization model (arming on the radio, TX inhibit, Remote TX).

## 5. Cycle 2 APIs

### 5.1 For Session 3 (radio firmware, C)

| API | Header | Meaning |
|---|---|---|
| `m17link_host_status(&st)` new fields `tx_inhibit`, `stream_capable/active/on_air/draining`, `cancel_pending`, `stream_queued/capacity`, `last_result/refusal`, `result_seq`, `tx_completed`, `zero_fill` | `m17link_rf.h` | host-link state for a "data link" screen (DATA ONLY is a transfer state, not a mode) |
| `m17link_host_cancel()` | same | stop the host's stream from the radio (operator cancel); never starts TX |
| `m17link_tx_inhibited(bool channel_rx_only)` | same | the same TX-inhibit answer the TX path uses |
| `m17l_rf_lq()`, `m17l_lq_current/heard/station`, `m17l_lq_active/rssi_avg/cbr_ppm/covers` | `m17l_rf_apps.h`, `m17l_lq.h` | link quality readers (seqlock, safe from the UI task) |
| `ui_svc_m17_linkq(addr, &out)` | Session 3's `ui_svc` (overlay 0205) | strong implementation in `m17l_rf_glue.c` under `CONFIG_M17LINK_LINKQ` |
| `m17l_msgr_quick_id`, `m17l_msgr_quick_defaults`, `m17l_msgr_set_quick` (empty text empties a slot; the lowest free id is given) | `m17l_msgr.h` | quick replies with stable ids |
| `m17l_quick_text_ok(text)` | same | the same check the record decoder uses (UTF-8, length, no controls) |
| message flags `M17L_MSG_F_LONG` (sent as plain SMS, no receipt), `M17L_MSG_F_CUT` (received text cut to the store size) | same | screens must mark both |
| `M17L_MSGR_TEXT` | same | compose limit: 80 in daily, 160 in `m17link-msg-long` |

### 5.2 For Session 1 (host, desktop)

| Item | Where | State |
|---|---|---|
| TNC status fixtures (GET_STATUS v2 answers for each state, with refusal codes) | `tests/fixtures/tnc_status_fixtures.json` | implemented, generated from the firmware code |
| Quick reply record `m17link.quick_replies` v1 and converter | `tools/quick_replies.py`, QUICK_REPLY_BACKEND.md | implemented and tested on both sides with one shared record |
| `QR_GET` / `QR_SET` KISS opcodes, capability bit 9 | QUICK_REPLY_BACKEND.md | **proposal only**: not in firmware; needs a decision |
| Hardware collection kit | `tools/diagnostics/hw_collect.py` | implemented; read-only commands only |

## 6. Overlay numbering

Session 2 owns 0100-0199 (`0100` C1a breakdown, `0101` host stream status, `0102` FFT in RAM A/B, `0103` refused
host stream cleanup, `0104` long messages). Session 3 owns
0200-0299. Shared overlays 0001-0099 were not edited.
