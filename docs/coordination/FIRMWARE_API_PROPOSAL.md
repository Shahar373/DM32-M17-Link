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

## 2. Link quality: what exists and what does not

| Metric | Available | Where | Note |
|---|---|---|---|
| RX frames, lost frames, LICH/LSF decode counts | yes | debug link `m17` and `m17link` views | counters |
| 1600 decode timing, late halves | yes | `m17link.c1600_*` | |
| Zero-filled TX frames | yes | status extension | |
| RSSI | yes, `rssi_dbm` and `noise` in the debug link's radio view | debug link | **no distance from RSSI**: not calibrated, depends on antenna and terrain |
| Corrected bits per received frame | partly: the stream decoder (`m17_frame.c`) returns the coded bits Viterbi corrected and the LICH Golay errors per frame; not kept per stream or exported | | proposal below |
| SNR, link margin, distance | **no** | | will not be invented |

Proposal (not implemented, needs agreement): per received stream, `rx_frames`, `rx_lost`, and the corrected coded
bits per frame (mean and maximum; 0 = clean) as a pre-FEC error figure, in the `m17link` view and later in a GET_LINK
opcode. It would be labeled as a decoder measurement, not as SNR or distance.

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

## 5. Overlay numbering

Session 2 owns 0100-0199 (`0100` C1a breakdown, `0101` host stream status, `0102` FFT in RAM A/B). Session 3 owns
0200-0299. Shared overlays 0001-0099 were not edited.
