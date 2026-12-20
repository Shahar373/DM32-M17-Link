# Radio backend interoperability: Pluto SDR path vs DM32 over KISS

Question: can the final vehicle deployment treat two backends as interchangeable, **Pluto SDR** (IQ, the SDR modem in this repository)
and a **DM32 connected through KISS** to the Raspberry Pi, and what does the Gateway get from each? Audit of documents and code
only: nothing was run against a radio, no value below is a measurement. Evidence label: **DOCUMENT/CODE REVIEW**.

Sources (all read): `docs/protocol/KISS_INTERFACE.md` (develop, §1, §2.1, §2.4, §2.5; §2.6 and capability bit 12 exist only in the
open PR #45), `docs/protocol/M17LINK_VD.md`, `docs/protocol/RELIABLE_MESSAGING.md` (PR #40, merged), the Gateway at PR #23 head
`9d3864a` (`radio/base.py`, `radio/modem.py`, `radio/dm32/__init__.py`, `gateway/docs/integration/DM32_GATEWAY_CONTRACT.md`) and
the SDR code at develop `9fc519c` plus this branch. "Gateway today" means what the Gateway code at `9d3864a` maps, not what the
medium could carry.

> **Round 7 update:** Gateway re-read at `edb2cf6`, firmware contract PR #53 (GET_DEVICE 93 bytes). The DM32 Gateway backend now maps `ack_result`, `text_crc`, `vd_repeat` and `reliable_owner` (G-5, needs firmware with PR #45, now on develop), so rows 2, 3 and 10 below describe `9d3864a` for the DM32 column. Voice, position and signal quality are still off on DM32. Provenance-classified semantics: [GATEWAY_FACING_SEMANTICS.md](GATEWAY_FACING_SEMANTICS.md); details and two Gateway defects (3200-mode frame counting): [ROUND7_FINALIZATION.md](ROUND7_FINALIZATION.md).
>
> **Round 6 update:** the Gateway was re-read at PR #23 head `32a04ce`. `text_crc`, the VD `DST`, `vd_repeats="report"` and the voice
> stats (`voice_rx`) are now mapped on the SDR (Pluto/split-SDR) path, so the "not mapped" remarks for the SDR column below describe
> `9d3864a`; the DM32 column is unchanged. The re-evaluated list, the host-ownership vectors and the `GET_DEVICE` (draft PR #51)
> comparison are in [ROUND6_RECEIVER_AND_GATEWAY.md](ROUND6_RECEIVER_AND_GATEWAY.md). PR #45 and #46 are merged since.

Legend: **yes** = available and mapped; **wire** = present on the medium but not mapped by the Gateway backend today;
**partial**; **no** = not available (the field must be `None`/unknown, never invented); **n/v** = not verified on hardware.

## Matrix

| # | Information | Pluto SDR path (SDR modem → Gateway `pluto`/`split_sdr`) | DM32 over KISS (Gateway `dm32` backend) | Difference / unavailable |
|---|---|---|---|---|
| 1 | **Text messages** (VD text, plain SMS 0x05) | **yes**: every CRC-valid packet; also failed-CRC *candidates* as diagnostics (never as messages) | **yes**: only CRC-valid packets are forwarded (port 0 RAW/SMS, port 1 full packet); the Gateway backend maps `text`/`sms` only | The radio forwards no failed packets: a lost message is invisible over KISS (no count) |
| 2 | **Raw wire id, ACKREQ, DST, message CRC** | SDR event: `vd_id`, `vd_ack_requested`, `vd_dst`, `vd_crc` (PR #48). Gateway wrapper today: `vd_id`, `ackreq`, LSF `dst`, payload mapped; **`text_crc` and a VD `DST` that differs from the LSF destination are not mapped** (**wire**) | Port 1 delivers LSF (SRC, DST) + type + data + CRC and port 0 the RAW bytes, so the whole VD message is **wire**; the Gateway backend takes `wire_id` from the SDK's `HostMessage` only; `ackreq`, `text_crc`, `ack_result` **not mapped** | Both can carry the same facts; neither Gateway mapping passes the CRC. The Gateway computes its own key from the payload when `text_crc` is `None` (self-consistent for retries) |
| 3 | **Acknowledgements** (VD type 6, result 0/1/2) | **yes**: standalone ACK packets from any station (`ack` event → `RxFrame("ack", ack_for, ack_result)`), duplicates/late ones delivered, corrupt ones never; Gateway wrapper maps them when `ModemReceiver` has a named `on_ack` (fixed in this branch) | **wire**: an ACK for a Gateway-chosen wire id arrives as a RAW VD packet; the SDK messenger only turns an ACK for **its own** sent message into state `delivered`, and the Gateway backend then emits `RxFrame("ack", ack_for=wire_id)` **without a result**. `reliable_owner="none"` for DM32 today. PR #45 (open) adds capability RELIABLE (bit 12) and host-owned receipts | Result 1 (duplicate) and 2 (rejected) are lost on the DM32 path today; the firmware acknowledges only after `Send receipts` is on, and (PR #40) as a packet, not tied to PTT |
| 4 | **Voice frames** | **yes**: 3200 and 1600, frame numbers, trusted/untrusted per frame, concealment fill, EOS | **partial**: port 2 stream frames (16 B payload + FN + EOS bit) while a host session is open (30 s rule, SESSION_HOLD bit 11); `VOICE_3200` only (VOICE_1600 never set); Gateway `dm32` capabilities: `rx_voice=False`, `tx_voice=False` | DM32 path has no voice in the Gateway today; no 1600 |
| 5 | **Position reports** | **yes**: VD location v1, META GNSS in an LSF; `location` event | **wire**: VD location is a RAW packet, forwarded on port 0/1; RX_META flag `location_vd` (GATEWAY_META builds only); Gateway `dm32` `rx_location=False` | Same data, one path decodes it for the Gateway, the other does not |
| 6 | **RSSI / signal quality** | `level_dbfs` (relative to full scale), `above_floor_db` and `snr_db` (both the estimated CNR of the burst); **`rssi_dbm` is `None`** and `fec_corrected` is `None` at event level until a calibration or per-frame feed exists | RX_META (capability GATEWAY_META bit 10, post-RC1 profile `m17link-preview-next` only): `rssi_dbm` i8 (last 20 ms sample, 0x7F unknown), `quality` 0..100 **only at stream end**, packets: unknown. RC1 images: **none**. Gateway `dm32` `signal_quality=False` | Different units and meaning (relative dBFS vs the radio's dBm, calibration unknown, n/v). Not comparable; a map or "best station" logic must not mix them |
| 7 | **Channel activity** (listen before talk) | `ActivityDetector`: IDLE / ENERGY / M17 / OTHER_ACTIVITY / UNKNOWN with age; UNKNOWN = busy; identifies non-M17 carriers (PR #48 fixes false BUSY after a long carrier) | GET_STATUS ext bits `channel_busy` (squelch open **or** M17 call) and `rx_active` (M17 call), valid only with the 0x20 valid bit, GATEWAY_META builds only; 20 ms radio sampling + host poll; RC1: unknown → Gateway uses the minimum gap (`min_tx_gap_s`, 1 s) | DM32 cannot tell non-M17 energy from an M17 call and has no sensitivity/age; its squelch is FM-oriented. No false-IDLE protection beyond the radio's own |
| 8 | **Receive timestamps** | event `time` (host wall clock derived from the block clock) and `sample` index; USB block jitter not characterised (n/v) | none from the radio; the host stamps on arrival (SDK `created` / `time.time()`) after UART latency (unknown, contract §2.5); RX_META `ref` counter orders receptions | Neither is a hardware time stamp. Latency differs by an unknown amount; do not compare timestamps across backends to sub-second precision |
| 9 | **Error and loss reporting** | counters (CRC failures, LSF failures, discontinuities, floor resets, non-finite samples); voice: `frames_missing`, `frames_untrusted`, `frames_lead_missing`, `tail_unknown` (G-3, this branch) | packets: only valid ones, **no count of dropped ones**; streams: a **0-byte frame** = signal lost before EOS (or TX underrun); a frame not forwarded leaves an FN gap (inferable); `quality` at stream end (Viterbi corrections, a lost frame counts as 18); RX_META `ref` gap = a reception not described | The DM32 path can report *that* a call ended abnormally and roughly how clean it was, not which frames/packets were lost |
| 10 | Reliable-message ownership | `reliable_owner="gateway"` only when `allow_physical` is on, TX is open and the receiver has `on_ack` (now true) | `"none"` today (no capability bit in develop); PR #45 (open): bit 12 RELIABLE, radio airs host packets once and sends no receipt while a gateway-role host is attached (HOST SIMULATION: confirmed in the scratch check below) | |
| 11 | Identity / simulation flag | `simulated` on every frame; label SYNTHETIC/LIVE | GET_INFO identity, capability bit 15 SIMULATION | |

## What this means for "interchangeable"

* **Common minimum that both backends can deliver to the Gateway**: text with source and destination; the VD wire id for addressed
  texts; an acknowledgement for a Gateway-chosen id (DM32 only once PR #45 and Gateway support land; the result byte not today);
  plain SMS. Everything else is **optional per backend** and the Gateway must keep it `None`/hidden when the backend does not offer it
  (its capability flags already do that: `signal_quality`, `channel_occupancy`, `rx_voice`, `rx_location`).
* **Not equivalent, do not paper over**: RSSI (units), channel activity (squelch vs spectral), loss detail (G-3), voice on DM32,
  timestamps. The UI/API must show the backend and the field's source.
* **Protocol differences to remember**: the SDR path sees non-CRC-valid candidates and other activity; the DM32 path sees only what
  the radio's demodulator accepted. The DM32 hears and forwards by its own squelch/CAN rules (CAN must match; no encrypted frames).
  On the DM32 the host's data line is also the PTT line (do not poll during calls: `KISS_INTERFACE.md` §2.4 caution).
* **Switchover test that does not need hardware**: both backends are built from one `Capabilities` object; the SDR side now has
  firmware-generated vectors (`sdr/tests/test_firmware_vectors.py`) so the same on-air bytes feed both mappings.

## Scratch check of PR #45 (superseded: merged, vectors committed in round 6)

The firmware generator (`sdr/tests/firmware_vectors/gen_reliable_vectors.c`) was rebuilt against the PR #45 head `a469262` in an
isolated worktree with the host declared as gateway (`m17l_msgr_set_host_owner`): the radio showed the Gateway-form text once and
sent **no** acknowledgement (0 packets; on develop it sends result 0 and result 1 for the repeat). HOST SIMULATION of firmware
logic only; PR #45 is open, so no vectors from it are committed here.

## Open items (owners)

* Gateway (state at `32a04ce`): `text_crc`, VD `DST`, `vd_repeats` and `voice_rx` are done on the SDR path; still open: head/tail loss in
  `engine.stats.lost`, a duration guard, and the DM32 backend (VD type-6 results, `ackreq`/`text_crc`/`vd_repeat`, `GET_DEVICE`).
* Firmware/hardware: RSSI calibration meaning, UART latency, whether RC1 images ever set the 0x20 valid bit: all **n/v**.

## Round 7: GET_DEVICE v1 at 93 bytes (PR #53) in the matrix

| Information | Pluto SDR path | DM32 `GET_DEVICE` (record 93 B) | Class |
|---|---|---|---|
| Who acknowledges now | Gateway (`reliable_owner`), SDR never | `ack_owner`, `host_role`, `link`, `link_why`, `host_role_lost` | DM32: MEASURED state of the radio |
| Latest host packet handled by the radio | transmit result returned to the caller | `host_pkt_id/result/refusal/vd_type/vd_id` (QUEUED is not aired) | DM32: MEASURED, latest only |
| Latest receipt for this radio | every heard ACK as an `ack` event | `rxack_result/id/src/age_ms` | both MEASURED; DM32 keeps one |
| Last station heard | per event `src` | `last_rx_src`, `last_rx_age_ms` | DM32: MEASURED, device-level, any destination |
| Counters / errors | receiver counters | rx/tx counters, six error counters since power-up | DM32 cumulative, not per call |
| Per-reception signal | `level_dbfs`, CNR | none (RX_META is separate, bit 10) | not comparable |

## Round 8: against Gateway 03efe8f, the GET_DEVICE age fields, and the F2 position interface

Verified by `sdr/corpus/compare_backends.py` (SIMULATION: the real Gateway DM32 backend's `_on_vd_in` / `_on_vd_ack` fed with the observer
dictionaries that `hostmsg._handle_vd` builds; the SDK parse of wire bytes from a real DM32 is *not* exercised) on the 18-case corpus:

| Gateway frame field | Pluto SDR path | DM32 host path | Result |
|---|---|---|---|
| text: `src dst text vd_id ackreq text_crc vd_repeat` | filled | filled | **identical** (clean, impaired, Hebrew, retry pair) |
| ack: `ack_for ack_result` (0 ok / 1 dup / 2 rejected) | filled | filled | **identical** |
| ack: `vd_id` (wire id of the ACK), `text_crc` | filled | not set | explained difference |
| position v1: `lat lon alt protocol fix_time` | filled | filled | **identical** (the SDR event spells `latitude`/`longitude`; the Gateway reads both) |
| position v1: `fix_valid` | not present | `true` (legacy map contract) | explained: neither carries a fix flag |
| `signal` (RSSI/SNR/level) | MEASURED from IQ | empty `SignalReport` (RX_META not mapped) | explained, DM32 `signal_quality=False` |
| `rx_time` | SDR block clock (host) | host wall clock at delivery (host) | explained, both HOST; neither a radio time |
| `can`, raw `payload` | filled | not forwarded | explained |
| voice (`voice_frames`, loss stats) | filled, 3200 and 1600 | **none** (`rx_voice=False`) | DM32 unsupported |
| plain SMS | VD observer path n/a | radio text path (`_on_in`) | not compared |

`GET_DEVICE` (PR #53) fields against Gateway-facing semantics, with the firmware session's written answers (source-read, **not executed on a radio**):

| Field | Meaning (firmware answer) | Class |
|---|---|---|
| `last_rx_age_ms`, `rxack_age_ms` | radio capture stamp vs the moment GET_DEVICE is answered; cable/host latency excluded; `0xFFFFFFFF` unknown | MEASURED at the radio, relative |
| `last_rx_src` | source of the latest LSF or CRC-valid packet at the host tap; any destination; CAN-filtered; per LSF/packet; only with an open M17 host session | MEASURED, device-level |
| zero-length KISS stream frame | end-of-reception marker for every call end (EOS normal; no EOS = abnormal, cause inferred) | end MEASURED, cause INFERRED |
| forwarded location VD | raw bytes only, VD v1 only, `RX_META.location_vd` flag, no radio timestamp | DECLARED by the sender |

The Gateway's `devstatus.py` still parses 69/74 bytes and ignores the 93-byte tail. Open on the firmware side: a CAN-squelch caveat that may suppress the 0-byte frame (unconfirmed).
