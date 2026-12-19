<!-- SPDX-License-Identifier: MIT -->
# Integration matrix (single table), RC2 lab-trial readiness

Labels: **SIM** = verified in simulation on the composite tree (real implementations + synthetic IQ), **HOST** = real code run on the
host, **GLUE** = verified only with a named bridge (D7), **BLOCKED**, **NOT VERIFIED**. **No row is HARDWARE_VERIFIED.**
Composite SHAs (round 2: develop `f48c665` incl. PR #40, Gateway `9d3864a`, SDR `cdc33c8`, firmware PR #45 `14ae1aa`): [README.md](README.md) section 1. Evidence column = test in `tests/system_integration/` (`test_voice_chain.py` = V,
`test_reliable.py` = R, `test_delivery_levels.py` = L, `test_traffic.py` = T).

| # | Feature | Status | Evidence | Blocker / defect | Owner |
|---|---|---|---|---|---|
| 1 | Telegram OGG -> Gateway -> SDR IQ -> receiver, 3200 | **SIM** | V `telegram_to_iq_to_receiver_3200_airtime` (50 frames = 2.0 s, bytes exact at CFO 3 kHz, 25 dB) | - | - |
| 2 | Same, Codec 2 1600 | **SIM** | V `1600_airtime_g1_closed`, `1600_and_3200_have_equal_voice_airtime` | G-1 **closed** by Gateway 749b2d0 (independently verified: 50 frames, 2.0 s in both directions) | Gateway (done) |
| 3 | DM32 PTT (simulated) -> IQ -> Gateway -> OGG, 3200 and 1600 | **SIM** | V `ptt_to_iq_to_gateway_to_ogg[3200/1600]` (duration = frames x 40 ms +-0.15 s) | PTT source is a simulation (D3) | Firmware (real audio path) |
| 4 | Half-duplex turnaround (own TX blanked, reply heard once) | **SIM** | V `half_duplex_turnaround...` | needs noisy gap (KNOWN_ISSUES 17) | SDR (floor estimator) |
| 5 | Consecutive calls | **SIM** | V `consecutive_calls...[0.3,0.6,1.0]` two streams, bytes exact | - | - |
| 6 | Interrupted call (no EOS) | **SIM** | V `interrupted_call...` short call delivered, missing time never invented | - | - |
| 7 | Lost / duplicated frames | **SIM** | V `lost_frames_keep_duration...` (3 missing frames concealed in place, counted by the receiver), `replayed_burst...` | **G-3**: the Gateway voice record shows `lost=0` | Gateway |
| 8 | Voice duration and airtime | **SIM** | V (above): airtime = payload + preamble/LSF/EOS | - | - |
| 9 | Reliable text DM32 -> Gateway (receipt) | **SIM, real path** | R `fw_to_gateway_real_path_acked_without_any_glue`: DELIVERED, 1 attempt, text shown once, no glue | - (I-1 closed in Gateway 0fa6d20 + SDR d92c47d) | - |
| 10 | Reliable text Gateway -> DM32 (receipt back) | **GLUE** | R `gateway_to_fw_with_glue_acknowledged_after_one_attempt`; real path stops at TRANSMITTED / `receipt_missing` (R `..real_path_ack_never_reaches_gateway_I2`) | **R-SDR-1 / U1**: SDR hands over no VD ack | **SDR** |
| 11 | Physical-backend reliable | **honest fallback** | R `physical_gateway_backend_refuses_reliable...`: owner "none" (plain SMS) even with `allow_physical` | follows #10 | SDR, then Gateway |
| 12 | Three-attempt maximum | **SIM/HOST** | R `everything_lost_stops_at_three_attempts` (both directions: exactly 3 copies, nothing after) | - | - |
| 13 | Exactly one retry owner | **SIM** | R `exactly_one_retry_owner_in_each_direction` (firmware retries stay 0 for Gateway traffic; Gateway adds no copy of firmware traffic) | - | - |
| 14 | Late acknowledgment | **HOST** | R `fw_to_gateway_late_ack_turns_unknown_into_delivered` (UNKNOWN -> DELIVERED) | Gateway side: after the last window the record stays TRANSMITTED with evidence `receipt_missing` (not DELIVERY_UNKNOWN) | Gateway (UI wording) |
| 15 | Duplicate suppression | **SIM** | R `lost_ack...gateway_shows_once` (acks 0 then 1), `lost_ack_gateway_retries_handheld_shows_once` | - | - |
| 16 | Legacy compatibility | **SIM** | R `legacy_firmware_peer...`, `legacy_firmware_sender...` (shown once, never claimed delivered, <= 3 copies) | - | - |
| 17 | Busy-channel deferral | **HOST** | R `busy_channel_defers...` (deferrals != attempts), `busy_forever_expires...`, broadcast never acked | on-air timing unmeasured | Firmware / operator |
| 18 | Concurrent GPS + voice + messaging | **SIM** | R `concurrent_gps_voice_and_messaging...` (no interference, one attempt, positions stored) | RF contention between them not measurable in simulation | operator |
| 19 | queued / transmitted / received / delivered / played | **SIM** | L (4 tests): voice ends at TRANSMITTED, no ack promotes it, text delivered only by a VD ack, **no "played" state exists or is produced** | playback on a handheld is unobservable by design | - |
| 20 | Vehicle channels (loss / corruption / false delivery) | **SIM** | `data/vehicle_channel.json` (REPORT_HE section 6) | M17 voice frames have no CRC: corrupted-but-trusted frames exist (0.2-2.4 % in deep fades at 12-18 dB) | SDR (trust metric) |
| 21 | Firmware reliable messenger on a handheld | **NOT VERIFIED** | PR #40 open, off by default, profile `m17link-preview-reliable` only | RC2 lab trial | Firmware / operator |
| 22 | DATA ONLY (mode C) in firmware | **BLOCKED** | IR-S4-3; PR #46 (APL receiver) **conflicts with PR #45** in `m17l_apps.c` | not in any firmware image; the two firmware PRs must be reconciled | Firmware |
| 23 | Multiple stations (4 real firmware messengers + Gateway) | **SIM** | T `four_stations_text_both_ways_no_cross_delivery`, `station_to_station_reliable_text...` (one attempt each, each inbox only its own text) | - | - |
| 24 | One acknowledger when a Gateway host is attached (PR #45) | **HOST (firmware half)** | T `radio_with_an_attached_gateway_host_does_not_acknowledge_PR45`: text shown, no ack, `ack_host_owned`=1; acks again when the host leaves | the host half (role over KISS) and the Gateway's ack of that traffic are not in this suite | Firmware / Gateway |
| 25 | Delayed acknowledgments | **SIM** | T `ack_delayed_into_the_second_window` (<=3 copies, shown once), `ack_arrives_after_every_window_is_spent` (receipt_missing first, a later verified ack promotes), `gateway_ack_delayed_past_the_firmware_window` | - | - |
| 26 | Gateway restart during pending delivery | **SIM** | T `gateway_restart_with_a_delivery_pending`: record survives, `receipt_unknown`, **no repeat after restart** (contract RELIABLE_GATEWAY_SIDE 7), a later verified ack still promotes | the message is not resumed (by design): the operator re-sends | Gateway (by design) |
| 27 | Consecutive bidirectional voice | **SIM** | T `eight_consecutive_bidirectional_calls[3200,1600]` (alternating, bytes exact, 4 RECEIVED each) | - | - |
| 28 | Concurrent GPS + voice + text, several stations | **SIM** | T `concurrent_gps_voice_text_from_all_stations` | RF contention not modelled | operator |
| 29 | Hourly TX budget (safety gate) | **SIM** | T `hourly_tx_budget_holds_messages_queued...`: never transmits past the cap, nothing lost, reason stated | - | - |
| 30 | Firmware fixed tables wrap | **HOST** | T `firmware_tables_wrap_without_losing_the_latest_delivery` (60 messages, sent table 8, inbox 12) | - | - |
| 31 | Long-running mixed traffic, memory and queues | **SIM** | T `mixed_traffic_soak...` 240 s wall (960 s firmware time): 119 out + 119 in + 240 GPS, 119/119 acknowledged, ~10 % acks lost and recovered, Gateway backlog <= 1, firmware sent table <= 8, process RSS 81 -> 84 MB | simulation time, not a 24 h run on a Pi | operator (Pi soak) |

## Unresolved defects (all have an owner)
| ID | Defect | Severity for the RC2 lab trial | Owner | Fix path |
|---|---|---|---|---|
| R-SDR-1 | SDR decoder rejects VD type 6; `ModemReceiver` has no `on_ack` -> reliable text over a real SDR path cannot be confirmed | blocks acknowledged Gateway -> DM32 text over the real SDR path; plain SMS and DM32 -> Gateway receipts work | SDR | accept type 6 in `decoder._packet`, expose `on_ack`; test = R `real_path_ack_never_reaches_gateway_I2` flips |
| G-3 | Voice record shows `lost=0` although the receiver counted missing frames | observability only | Gateway | carry `voice_stats` into `evidence.engine.stats`; test = V `lost_frames_are_visible...` XPASS (remove marker) |
| M-1 | No CRC on M17 voice stream frames: corrupted-but-trusted frames at low SNR in fast fades | audible clicks, never a false text (packets are CRC-guarded) | SDR | mark low-confidence frames untrusted (`frames_untrusted` exists) before concealment |
| M-2 | 1-symbol-delay multipath (200-208 us) causes phase-dependent ISI | not a vehicle case (vehicle delay spreads are 1-20 us, no ISI) | SDR (optional) | equaliser, IR-S4-7 |
| C-1 | Gateway final state after the last unanswered window is TRANSMITTED + `receipt_missing` | wording in the UI | Gateway | none needed for correctness |
| F-1 | PR #40 reliable messenger not merged and in no shipped profile | blocks the firmware half of acknowledged messaging | Firmware | merge decision, profile choice |
| F-2 | DATA ONLY not in a firmware image | out of scope for this lab trial | Firmware | IR-S4-3 |

## Round 2: blockers re-evaluated on the refreshed composite
| ID | Status on the refreshed composite | Evidence |
|---|---|---|
| R-SDR-1 | **still open** (SDR `cdc33c8` has no `on_ack`; decoder rejects VD type 6) | R `physical_gateway_backend_refuses_reliable...`, `gateway_to_fw_real_path_ack_never_reaches_gateway_I2` still pass as defect witnesses |
| G-3 | **still open** (Gateway `9d3864a`: record `lost=0`) | V xfail, protected by the exact-set guard |
| G-1 | closed, re-verified | V `1600_airtime_g1_closed`, `8 consecutive calls[1600]` |
| M-1, M-2 | unchanged (no SDR change) | `vehicle_channel.json` |
| F-1 | **closed**: PR #40 is merged into develop (`7a64195`) | develop |
| F-3 (new) | PR #46 (DATA ONLY receiver) conflicts with PR #45 in `m17l_apps.c`; they cannot both merge as they are | `build_composite.sh` output, `data/composite_shas.json` |
| T-1 (new, test coordination) | `tests/datavoice/test_gateway_integration.py` on develop still has the strict G-1 xfail, which XPASSes against the fixed Gateway; the Gateway branch removes it (003d886), so the informational `integration` job is red until PR #23 merges | datavoice run against the composite |

## Regression results on the refreshed composite (SIMULATION / HOST)
| Suite | Result |
|---|---|
| `tests/system_integration` (this PR) | 54 passed, 1 xfailed (G-3); guard OK |
| `tests/datavoice` (own process) | 161 passed, 2 skipped (no tree variables); with `DV_GATEWAY_TREE`: 9 passed, 1 skipped, 1 XPASS(strict) = T-1 |
| Gateway: reliable, dv engine, voice, delivery, messages unit tests | 78 passed |
| SDR `sdr/tests/offline_integration` | 20 passed |

Closed in this review: **G-1** (verified), **G-2** (824dc91), **I-1** (ACKREQ and CRC reach the Gateway: SDR `vd_ack_requested` + Gateway
0fa6d20), **I-3** (Gateway TX adapter R-TX-1, gated by `allow_physical`, off).
