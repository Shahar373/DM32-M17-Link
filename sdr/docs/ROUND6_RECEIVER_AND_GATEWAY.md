# Round 6: receiver correctness (G-6), Gateway re-evaluation at 32a04ce, ownership, GET_DEVICE

Labels: **SYNTHETIC** (generated IQ + channel model), **HOST SIMULATION** (firmware C logic on a host, firmware untouched), **SIMULATION**
(Gateway simulator backend), **DOCUMENT/CODE REVIEW**. **HARDWARE: not verified** (no radio, no Pluto, no RF, no Telegram in this round).
Gateway reference: PR #23 `feature/gateway` at `32a04ce` (read-only checkout; the earlier review used `9d3864a`, which predates the
changes below). Firmware reference: develop with PR #40, #45, #46 merged.

## 1. G-6: one corrupted frame number inflated a call (PR #44)

**Reproduced** with PR #44's own deterministic case (`tests/system_integration/test_voice_chain.py::_fn_inflation_case`: 1.619 s call,
SimDM32 fixture seed 8, 22 dB, CFO -2819.5 Hz, one 60 ms dropout at 0.7419 s, channel seed 8, real Gateway `M17Demodulator`), SYNTHETIC:

| Receiver | Frames sent | Frames in the record | `frames_missing` | Duration |
|---|---|---|---|---|
| develop before PR #49 | 41 | **8082** | 8043 | **323 s** |
| after PR #49 (span plausibility rule) | 41 | 41 | 3 | 1.64 s |
| this round (+ airtime bound) | 41 | 41 | 4 | 1.64 s |

PR #44's `tools/system_integration/fn_inflation.py` logic (2 s call, 40 trials per case, random CFO, 22 dB): develop before #49 inflated
18/40 (60 ms), 16/40 (120 ms), 19/40 (250 ms), 18/40 (500 ms) calls, worst 12717 frames; **with this round's code 0/200** (max 50 = frames
sent), and 0/40 without a dropout.

**What PR #49 did not yet cover (found by the adversarial tests below).** A *trusted* corrupted number within 125 slots (5 s) was accepted at
once, and several corrupted numbers could chain (each within its own limit) to a span far beyond the call; out-of-span frames were also
stored in the frame dictionaries (memory not bounded by the span). **This round:**

* `VoiceAssembler._place` bounds the whole span by the signal time elapsed since the first placed frame: `span <= elapsed / 40 ms + AIR_SLACK`
  (12 slots = 0.48 s: events of one input block share a time stamp), in addition to the trusted/untrusted jump limits. Chained garbage cannot exceed the airtime that really passed; a genuine
  outage (time did elapse) is still bridged and counted as missing frames.
* A trusted frame *behind* the span may move its start back only within the same room.
* A frame outside the span after placement is counted (`frames_implausible`) and **not stored**: dictionary size is bounded by the span,
  so memory and the generated concealment (`codec_bytes`, <= 16 bytes per slot) are bounded by the real call length.

**Validation** (`sdr/tests/test_g6_voice_span.py`, 75 tests, SYNTHETIC/HOST; the chain and trusted-garbage tests FAIL on the PR #49 code):
fades of 20/40/60/120/250/500 ms x five corrupted-number values; 20 random sequences of consecutive corrupted numbers (trusted and not);
duplicated and reordered frames; wraparound from 0x7FF0/0x7FFB/0x7FFF; missing first frames (reported as `frames_lead_missing`); missing last
frames and missing EOS (`tail_unknown`); a receiver reset mid-stream (two clean streams); calls of 3, 4, 25, 1500 and 30000 frames (1200 s);
and 30 IQ-level runs (5 fade lengths x 6 seeds) through the real receiver. Asserted for each: span <= elapsed airtime + slack, <= frames
sent + 2 at IQ level, dictionary size <= span + 1, concealment bytes <= span x 16, counted loss <= frames not heard.

**Honest loss is preserved.** A real 2 s outage still yields 50 `frames_missing` (test `test_real_outage_longer_than_the_slack_is_still_bridged`);
head loss is `frames_lead_missing`, an unknown tail is `tail_unknown`, rejected numbers are `frames_implausible`. What is *not* knowable and is
therefore not claimed: the tail without an EOS, and a corrupted number that happens to land inside the span and the airtime allowance (at most
`AIR_SLACK` slots = 0.48 s of extra span).

> **Superseded by round 7 for the current head:** items 1 and 2 of the "still missing" list below were done by the Gateway after `32a04ce`
> (validated `loss` block, 125 s guard) and the DM32 backend now maps ACK results; see [ROUND7_FINALIZATION.md](ROUND7_FINALIZATION.md) for `edb2cf6`.

## 2. Gateway `32a04ce`: adoption findings re-evaluated

Real Gateway code, `M17LINK_REQUIRE_REAL=1` (a missing tree fails, never skips): `sdr/tests/offline_integration/` 47 tests
(`test_gateway_vgw_real.py` 10 + `test_gateway_round6.py` 17 + the rest). Findings reported against `9d3864a`:

| Finding (then) | Status at `32a04ce` | Evidence |
|---|---|---|
| Wrapper has no `vd_repeats` option; retries never re-acknowledged | **CLOSED** (commit 9f303ee): `M17Demodulator(vd_repeats=...)`, Pluto/split-SDR pass `"report"` when `reliable.enabled and allow_physical` | `test_wrapper_option_vd_repeats_report...`, `test_gateway_own_wrapper_default_cannot_reacknowledge...` |
| `text_crc` not mapped | **CLOSED** | `test_text_crc_and_vd_dst_are_preserved_by_the_wrapper` (the stale assertion `text_crc is None` was corrected) |
| VD `DST` not mapped | **CLOSED** (`dst = vd_dst or LSF dst`; ACK `dst` likewise) | same test; ACK results below |
| ACK result 0/1/2 | **CLOSED** at the wrapper; the Gateway reacts correctly: 0 and 1 -> `ACKNOWLEDGED`, 2 -> `FAILED` "rejected" and never repeated | `test_ack_results_0_1_2...`, `test_gateway_reaction_to_each_ack_result` |
| Firmware-generated messages | **PASS** through the wrapper (text, retry byte-identical, ACKs 0/1, UTF-8, Gateway-form text) and through the real Gateway (ACK 0 then 1 for the repeat) | `test_firmware_generated_packets_through_the_gateway_wrapper`, `test_firmware_retry_and_duplicate_receipts...` |
| Signal metadata | **PASS**: `SignalReport` on text and ACK frames (dBFS and CNR; `rssi_dbm` stays `None`) | `test_signal_metadata...` |
| G-3 voice loss invisible | **PARTLY CLOSED**: `RxFrame.voice_rx` carries the whole receiver stats and `evidence.receiver` stores them (including `frames_lead_missing`, `tail_unknown`, `frames_lost_min`); `evidence.engine.stats.lost` = interior `frames_missing` | `test_voice_loss_reaches_the_gateway_record_and_what_it_omits` |
| G-6 inflated call in the Gateway record | **CLOSED by the receiver** (record duration <= call length + 0.5 s through the real `VoiceService`) | `test_g6_the_gateway_record_of_an_inflated_stream_is_bounded_now` |

**Still missing in the Gateway head (Gateway-owned, not changed here):**

1. `evidence.engine.stats.lost` ignores head loss and the `rx` summary omits `frames_lead_missing`, `tail_unknown`, `frames_implausible`,
   `frames_lost_min`: a call that lost its first frames and has no EOS shows `lost` lower than the truth in the field a UI is likely to
   read (the full numbers are in `evidence.receiver`). Suggested: `lost = frames_lost_min + engine_lost` and copy `tail_unknown`.
2. No independent duration guard in `VoiceService` (cap by airtime / by a maximum plausible call length). The receiver now bounds the
   span, but a second, cheap guard in the Gateway protects any future backend (DM32 voice) that has the same frame-number weakness.
3. DM32 backend (`radio/dm32`): `reliable_owner="none"`; ACKs are reported without a result, `text_crc`, `ackreq` and `vd_repeat` are not
   mapped; it does not read `GET_DEVICE` (PR #51) or the ownership bits of PR #45; no voice, no location, no signal quality.
4. PR #23 itself is unmerged: develop has no Gateway, so the CI `integration` job (PR #44's tests) still reports the strict XPASS of G-1
   on develop; those tests belong to the data-only-voice session.

## 3. Firmware vectors and ownership (PR #40, #45, #46 merged; HOST SIMULATION + SYNTHETIC IQ)

The generator was rebuilt on develop: the 14 earlier packets are **byte-identical**; three packets and a `counters` block were added for
host ownership (`m17l_msgr_set_host_owner`). Results (firmware untouched):

| Scenario | On the air | Counters |
|---|---|---|
| radio-owned receiver, text + repeat (Gateway-form) | ACK 0 then ACK 1 (receiver acknowledges) | `acks_tx 2`, `dup_reacked 1`, inbox 1 |
| **host-owned** receiver, radio sender | text, retry, retry from the **sender radio**; no receipt | `ack_host_owned 3`, `acks_tx 0`, sender `retries 2`, inbox 1 |
| **host-owned** receiver, Gateway-form text + repeat | nothing | `ack_host_owned 2`, `acks_tx 0`, inbox 1 |

Ownership transitions: **receipts**: radio -> host as soon as a gateway-role host is attached (nobody else acknowledges; the Gateway acknowledges
0 then 1 for the repeat, test above); back to the radio when the host session ends (`host_role_lost` in PR #51). **Retries**: always the original
sender: the sender radio (firmware) or the Gateway (sender role); the SDR layer is **never** a retry or receipt owner (`meta["retry_owner"]="caller"`,
no retry/schedule/resend member on `ModemReceiver`/`M17Transmitter`, `test_sdr_layer_exposes_no_retry_or_receipt_owner_of_its_own`). The SDR
only reports what it heard (a repeat is flagged `vd_repeat` in report mode) and transmits what it is given.

## 4. Pluto vs DM32 and `GET_DEVICE` (draft PR #51, `201ab7f`; DOCUMENT/CODE REVIEW, not merged, not run on a radio)

`GET_DEVICE` (0x0A, capability bit 13, record v1, 74 bytes) is a **pull**, read-only record of the *radio's own state*: role, TX authorization,
session/held/busy/RX-active flags, `last_rx_src` and its age, power-up counters (RX LSF/packets/stream frames, TX packets/streams, six
error counters), role switches, rights dropped, `ack_owner`, `link` and `link_why`, `host_role_lost`. Every field is valid only with its
valid bit. It is **device and session telemetry**; it says nothing about a particular reception.

| | SDR metadata (Pluto path) | `GET_DEVICE` (DM32 over KISS) |
|---|---|---|
| Granularity | per event: per message, per ACK, per voice stream | per request: cumulative counters since power-up, one snapshot |
| Delivery | push (events / `RxFrame`) | pull (host asks; must not poll during a call: the data line is also PTT) |
| Signal | `level_dbfs`, `snr_db`/`above_floor_db` (CNR estimate) per burst; `rssi_dbm` None | none; per-reception `RX_META` (rssi dBm i8, quality at stream end) is a separate feature; "no live RSSI" is stated as UNAVAILABLE |
| Loss | exact interior loss, lead loss, tail unknown, implausible numbers | counters only (`err_ring_drops`, `err_untrusted`); which frames were lost is not reported; a 0-byte stream frame marks an abnormal end |
| Identity / source | `src`, `dst`, wire id, CRC, `vd_repeat`, `simulated` | `last_rx_src` (latest LSF, base-40), no message fields |
| Ownership | `meta["retry_owner"]="caller"`, `reliable_owner` from the Gateway | `ack_owner` (radio/host), `host_role`, `link`, `link_why`, `host_role_lost`: **the only source of who acknowledges right now** |
| Channel | `ActivityDetector`: IDLE/ENERGY/M17/OTHER/UNKNOWN with age | `channel_busy`, `rx_active` bits (squelch or M17; cannot tell non-M17 energy) |
| Time | event wall time from the block clock | `last_rx_age_ms` relative age; no absolute time |
| Authorization | not applicable (the Gateway's TX gate, TX disabled by default) | `auth` (information only, never grants anything) |

Consequences for an interchangeable-backend Gateway: do **not** merge the two into one "signal" or "loss" figure; show the backend as the source;
use `GET_DEVICE` for session health, role and ownership (a Gateway on DM32 should read `ack_owner`/`link` before trusting that receipts are
its own), and SDR events for per-reception quality. Nothing in `GET_DEVICE` replaces the SDR's loss evidence, and the SDR has no equivalent
of role, authorization or session ownership (they would be Gateway-side facts). Risks to flag to the Gateway/firmware sessions: `GET_DEVICE`
is unmerged (draft, based on PR #50) and the vector in its document is the only check on field offsets here (not re-derived in this round).

## 5. Not verified

Anything on hardware: real DM32 emission of the vectors, the Pluto receiving them, RSSI calibration, UART latency, real fading statistics
(the fade studies are synthetic channel models), GET_DEVICE behaviour on a radio, coherent reception (stays experimental, never default).
