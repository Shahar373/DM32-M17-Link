<!-- SPDX-License-Identifier: MIT -->
# Integration matrix (single table), RC2: single-handheld system acceptance (round 3)

Labels: **SIM** = verified in simulation on the composite tree (real implementations + synthetic IQ), **HOST** = real code (firmware C
or Python) run on the host, **GLUE** = verified only with a named bridge, **UNAVAILABLE** = the interface does not exist in the tree,
**BLOCKED**, **NOT VERIFIED**. **No row is HARDWARE_VERIFIED.** Product scope for round 3: ONE field handheld and ONE vehicle Gateway
(the multi-station rows stay as regression coverage only).
Composite SHAs (round 3): [README.md](README.md) section 1 and `data/composite_shas.json`. Evidence column = test in
`tests/system_integration/` (V `test_voice_chain.py`, R `test_reliable.py`, L `test_delivery_levels.py`, T `test_traffic.py`,
P `test_paths.py`, ROLE `test_roles.py`, ACC `test_acceptance.py`, RE `test_reeval.py`). Per-hop labels of every path A / path B
scenario are in `data/matrix_round3.json`.

## Round 3: previous findings re-evaluated against the CURRENT code (measured, not assumed)
| ID | Round-2 status | Round-3 status | Evidence (all run on the round-3 composite) |
|---|---|---|---|
| G-1 (1600 airtime) | closed | **closed, re-verified** | V `1600_airtime_g1_closed`, `8 consecutive calls[1600]`; datavoice suite 161 passed |
| G-3 (voice record `lost=0`) | open | closed in `c5c436b`, **REGRESSED in `edb2cf6` for 3200 (G-3r)**; was CLOSED (Gateway `c5c436b`): `stats.lost == frames_missing` exactly (0 / 3 / 10 for 0 / 120 / 400 ms dropouts) plus the receiver block | V `lost_frames_are_visible_in_the_gateway_voice_record_g3_closed[3 params]` (the strict xfail turned XPASS and was replaced by an exact-value test) |
| R-SDR-1 (SDR hands over no VD ack) | open | **CLOSED**: SDR PR #48 (`on_ack`, `vd_repeats="report"`) + Gateway `9f303ee` feature detection; real path ACK reaches the Gateway with NO glue | R `physical_gateway_backend_hands_reliable...R_SDR_1_closed`, R `gateway_to_fw_real_path_ack_reaches_gateway_without_glue_R_SDR_1_closed`; the D7 glue is retired (fleet default off) |
| R-TX-1 (physical TX adapter) | in Gateway, gated | **closed in code, unverified on a radio**: Gateway `frame_baseband` and SDR `modem_tx` produce frames the Gateway receiver decodes with the same fields; deterministic (retry = same samples); `allow_physical` still defaults off | RE `r_tx_1_*` |
| Q1 (who repeats a host packet) | open | **firmware half answered** (RELIABLE bit 12, section 8.4 of the contract) / **Gateway half OPEN = G-5** | P `q1_state_today...`, strict xfail P `lost_air_packet_is_repeated_by_the_gateway_q1_gateway_half` |
| T-1 (datavoice strict G-1 xfail XPASS) | open | **CLOSED** (removed in `003d886`); datavoice with the Gateway tree: 161 passed, 2 skipped, no XPASS | `tests/datavoice` with `DV_GATEWAY_TREE` |
| IR-S4-8 (second call lost after a digital-zero gap) | workaround (noisy gap) | **CLOSED** through the Gateway demodulator (gaps 0.1 / 0.3 / 1.0 s, both calls bytes-exact) | RE `ir_s4_8_digital_zero_gap_keeps_both_calls` |
| Long-carrier false BUSY | open | **CLOSED**: BUSY (never IDLE) while a 5 s carrier is present, IDLE afterwards | RE `long_non_m17_carrier_reads_busy_while_present_and_idle_after` |
| M-1 corrupted-but-trusted voice frames | open | open, unchanged | `data/vehicle_channel.json`; endurance voice (report) |
| **G-5 (new)** | - | **OPEN, owner Gateway** (`radio/dm32`): reliable_owner stays "none" although the firmware reports RELIABLE; no gateway role declared; a Gateway text lost on the air is sent once and not repeated; a late receipt after a restart is not applied on PATH B | P `q1_state_today`, ACC `late_ack_after_gateway_restart`, ROLE `gateway_does_not_declare_a_role_today` |
| **G-6 (new)** | - | **OPEN, owners SDR (`voice.py`) then Gateway**: ONE 60-120 ms dropout corrupts a frame number and inflates a call: a 1.6 s call becomes a 323 s record (8043 "lost" frames) that is encoded and forwarded; `data/fn_inflation.json` measures the rate | V `g6_witness...`, strict xfail V `g6_a_short_dropout_must_not_inflate_the_call_duration`; found by the 31-minute endurance run |
| **F-3 (new)** | - | **CLOSED**: #46 merged into develop; #42 merges cleanly (ebab788); 23/23 firmware unit tests pass | RE `composite_firmware_apps_compile...`, `tools/system_integration/resolutions/` |
| **F-4 (new, minor)** | - | DATA ONLY (PR #46) compiles only with RELIABLE and POSREP on | RE docstring |

## Round 3: two independent end-to-end paths (single handheld)
PATH A = Telegram fixture -> Gateway -> SDR modem -> synthetic IQ -> firmware messenger (host build). PATH B = Telegram service (mock
transport) -> Gateway -> Dm32 KISS adapter -> firmware KISS port (host build) -> simulated air -> field handheld messenger (host build).
| Scenario | PATH A | PATH B | Notes |
|---|---|---|---|
| Hebrew text, Telegram -> handheld | **SIM** P `a_forward_hebrew_text...` ACKNOWLEDGED after 1 TX | **SIM** P `b_forward_hebrew_text_telegram_service...` ACKNOWLEDGED, Telegram user told | exact bytes, once |
| Hebrew text, handheld -> Telegram | **SIM** P `a_reverse...` DELIVERED, 1 try | **SIM** P `b_reverse...` once to Telegram, handheld DELIVERED | PATH B receipt comes from the vehicle radio's messenger |
| Voice both directions | **SIM/SYNTHETIC** P `a_forward_voice...` (handheld end = SimDM32 double) | **UNAVAILABLE** (Dm32 backend: rx_voice = tx_voice = False; honest FAILED, nothing aired) | the DM32 KISS cable carries no voice |
| GPS | injected frames (Gateway pipeline REAL) | **UNAVAILABLE** (rx_location False) | |
| Lost air packet | Gateway retries <= 3, handheld shows once (R tests) | **KNOWN GAP G-5**: one attempt, honest TRANSMITTED | |
| Operator confirmation / arming | n/a | P `b_without_operator_confirmation_nothing_is_aired` | |

## Round 3: one-to-one acceptance (ACC) and Device Roles (ROLE)
All rows PASS (HOST / SIMULATION). ACC: exactly-once burst (6+6 Hebrew), lost ACK + repeated packet, late ACK after restart (final state
TRANSMITTED on PATH B = G-5), GPS while 4 messages pending, Telegram outage and recovery (3 texts forwarded once after recovery),
Gateway restart with an unacknowledged message (never repeated), radio disconnect/reconnect (queue survives), legacy handheld,
concurrent voice + GPS + text, busy vs unknown vs clear channel. ROLE: [ROLES_ROUND3.md](ROLES_ROUND3.md) (the Device Roles
architecture itself is NOT in any head: not available).

## Rounds 1 and 2 (kept as regression coverage; labels as in those rounds, some statuses superseded by the table above)
| # | Feature | Status | Evidence | Blocker / defect | Owner |
|---|---|---|---|---|---|
| 1 | Telegram OGG -> Gateway -> SDR IQ -> receiver, 3200 | **SIM** | V `telegram_to_iq_to_receiver_3200_airtime` (50 frames = 2.0 s, bytes exact at CFO 3 kHz, 25 dB) | - | - |
| 2 | Same, Codec 2 1600 | **SIM** | V `1600_airtime_g1_closed`, `1600_and_3200_have_equal_voice_airtime` | G-1 **closed** by Gateway 749b2d0 (independently verified: 50 frames, 2.0 s in both directions) | Gateway (done) |
| 3 | DM32 PTT (simulated) -> IQ -> Gateway -> OGG, 3200 and 1600 | **SIM** | V `ptt_to_iq_to_gateway_to_ogg[3200/1600]` (duration = frames x 40 ms +-0.15 s) | PTT source is a simulation (D3) | Firmware (real audio path) |
| 4 | Half-duplex turnaround (own TX blanked, reply heard once) | **SIM** | V `half_duplex_turnaround...` | needs noisy gap (KNOWN_ISSUES 17) | SDR (floor estimator) |
| 5 | Consecutive calls | **SIM** | V `consecutive_calls...[0.3,0.6,1.0]` two streams, bytes exact | - | - |
| 6 | Interrupted call (no EOS) | **SIM** | V `interrupted_call...` short call delivered, missing time never invented | - | - |
| 7 | Lost / duplicated frames | **SIM** | V `lost_frames_keep_duration...`, `replayed_burst...`, `lost_frames_are_visible...g3_closed` | G-3 closed; **G-6** (frame-number inflation) open | SDR / Gateway |
| 8 | Voice duration and airtime | **SIM** | V (above): airtime = payload + preamble/LSF/EOS | - | - |
| 9 | Reliable text DM32 -> Gateway (receipt) | **SIM, real path** | R `fw_to_gateway_real_path_acked_without_any_glue`: DELIVERED, 1 attempt, text shown once, no glue | - (I-1 closed in Gateway 0fa6d20 + SDR d92c47d) | - |
| 10 | Reliable text Gateway -> DM32 (receipt back) | **SIM, real path** | R `gateway_to_fw_real_path_ack_reaches_gateway_without_glue_R_SDR_1_closed` (no glue) | R-SDR-1 closed in round 3 | - |
| 11 | Physical-backend reliable | **SIM (capability decision)** | R `physical_gateway_backend_hands_reliable...`: owner "gateway" only with receipts + `allow_physical` + TX enabled, else "none" | unverified on a radio | operator lab |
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
| 22 | DATA ONLY (mode C) in firmware | **HOST** | PR #46 merges cleanly on develop (with #45): file compiles in all supported configs, 23/23 firmware unit tests pass | not in any firmware image; only #42 needs an INDEX.md resolution (F-3) | Firmware |
| 23 | Multiple stations (4 real firmware messengers + Gateway) | **SIM** | T `four_stations_text_both_ways_no_cross_delivery`, `station_to_station_reliable_text...` (one attempt each, each inbox only its own text) | - | - |
| 24 | One acknowledger when a Gateway host is attached (PR #45) | **HOST (firmware half)** | T `radio_with_an_attached_gateway_host_does_not_acknowledge_PR45`: text shown, no ack, `ack_host_owned`=1; acks again when the host leaves | the host half (role over KISS) and the Gateway's ack of that traffic are not in this suite | Firmware / Gateway |
| 25 | Delayed acknowledgments | **SIM** | T `ack_delayed_into_the_second_window` (<=3 copies, shown once), `ack_arrives_after_every_window_is_spent` (receipt_missing first, a later verified ack promotes), `gateway_ack_delayed_past_the_firmware_window` | - | - |
| 26 | Gateway restart during pending delivery | **SIM** | T `gateway_restart_with_a_delivery_pending`: record survives, `receipt_unknown`, **no repeat after restart** (contract RELIABLE_GATEWAY_SIDE 7), a later verified ack still promotes | the message is not resumed (by design): the operator re-sends | Gateway (by design) |
| 27 | Consecutive bidirectional voice | **SIM** | T `eight_consecutive_bidirectional_calls[3200,1600]` (alternating, bytes exact, 4 RECEIVED each) | - | - |
| 28 | Concurrent GPS + voice + text, several stations | **SIM** | T `concurrent_gps_voice_text_from_all_stations` | RF contention not modelled | operator |
| 29 | Hourly TX budget (safety gate) | **SIM** | T `hourly_tx_budget_holds_messages_queued...`: never transmits past the cap, nothing lost, reason stated | - | - |
| 30 | Firmware fixed tables wrap | **HOST** | T `firmware_tables_wrap_without_losing_the_latest_delivery` (60 messages, sent table 8, inbox 12) | - | - |
| 31 | Long-running mixed traffic, memory and queues | **SIM** | T `mixed_traffic_soak...` 240 s wall (960 s firmware time): 119 out + 119 in + 240 GPS, 119/119 acknowledged, ~10 % acks lost and recovered, Gateway backlog <= 1, firmware sent table <= 8, process RSS 81 -> 84 MB | simulation time, not a 24 h run on a Pi | operator (Pi soak) |

## Unresolved defects after round 3 (all have an owner; closed ones are listed in the table at the top)
| ID | Defect | Severity for the single-handheld deployment | Owner | Fix path |
|---|---|---|---|---|
| G-5 | Gateway does not consume capability bit 12 (RELIABLE) nor declare the gateway role: a Gateway text lost on the air is sent once; late receipt after a restart not applied (PATH B) | the vehicle -> handheld direction has no retry: honest states, but delivery depends on one transmission | Gateway (`radio/dm32`) | set `reliable_owner="gateway"` when GET_INFO has bit 12, declare ROLE_GATEWAY, acknowledge field texts itself; test = P `lost_air_packet_is_repeated...` XPASS (remove marker + line in EXPECTED_XFAIL.txt) |
| G-6 | One corrupted frame number inflates a voice call (1.6 s -> 323 s record) after a 60-120 ms dropout | memory/CPU and a wrong, very long voice message to Telegram; not a TX safety issue | SDR (`voice.py` accept `last_fn` only from trusted frames / bound by elapsed airtime), then Gateway (cap duration by airtime) | test = V `g6_a_short_dropout...` XPASS |
| M-1 | No CRC on M17 voice stream frames: corrupted-but-trusted frames in fast fades | audible clicks, never a false text (packets are CRC-guarded) | SDR | mark low-confidence frames untrusted |
| M-2 | 1-symbol-delay multipath (200-208 us) -> phase-dependent ISI | not a vehicle case | SDR (optional) | equaliser, IR-S4-7 |
| C-1 | final state after the last unanswered window is TRANSMITTED + `receipt_missing` | wording in the UI | Gateway | none needed |
| F-1 | PR #40 reliable messenger is merged but off by default, in no shipped profile and never run on a radio | blocks the firmware half of acknowledged messaging on real hardware | Firmware / operator | lab trial |
| F-2 | DATA ONLY (PR #46) not merged, in no firmware image | out of scope for the first lab trial | Firmware | IR-S4-3 |
| F-3 | (closed) PR #42/#46 conflicts | none left | Firmware | - |
| F-4 | DATA ONLY needs RELIABLE and POSREP to compile | build-config constraint | Firmware | document / guard in CMake |

## Round 2 blockers: superseded by the round-3 table at the top

## Round 4 verdicts (composite `02de192`, see ACCEPTANCE_REPORT_HE.md)
| Item | Verdict |
|---|---|
| G-6 | CLOSED and verified (PR #49 + #54 + Gateway guard; original 8082-frame case, 0/40 inflation, wrap, memory bounds) |
| G-5 | Gateway to handheld FIXED in the supported config (9 scenarios); handheld to Gateway **G-5b OPEN** (22/60 DELIVERED in 60 min at the default status cadence); G-5c open (safe) |
| G-3 | **G-3r**: regressed for Codec 2 3200 in Gateway `edb2cf6` (frame-unit bug in the guard) |
| I-2 | CLOSED (SDR PR #48) |
| GET_DEVICE 69/74/93 | PASS |
| Device Roles (#50/#51/#53) | PASS (real firmware code) |
Detailed per-test rows: `data/matrix_round4.json`.
