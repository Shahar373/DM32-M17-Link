# Round 7: G-6 final validation, current Gateway (edb2cf6), DM32 vs Pluto, offline corpus

Labels: **SYNTHETIC**, **HOST SIMULATION**, **SIMULATION** (Gateway simulator), **DOCUMENT/CODE REVIEW**. **HARDWARE: not verified.**
No hardware, RF, Telegram or firmware change. RX 1.0 MS/s / TX 1.2 MS/s unchanged; coherent reception experimental and never default.
Heads under test: SDR develop `d3b19a1` (PR #54 merged); Gateway PR #23 `edb2cf6` (read-only); firmware contract PR #53 `38419af` (open).

## 1. G-6 final: the airtime allowance

`VoiceAssembler` bounds `span <= elapsed signal time / 40 ms + AIR_SLACK` (kept as is). Experiment (`sdr/benchmarks/air_slack_study.py`; the
bound switched off, the slack each trusted frame would have needed, a clean call, SYNTHETIC):

| Input blocks | Slots needed (250 kS/s and 1 MS/s) |
|---|---|
| fixed 1 ms ... 250 ms, and 0.5 s (sliced at 0.25 s) | 2 |
| `variable` chunker (blocks 1 sample ... 0.262 s) | 2 to **7** |
| hand-built events with a stuck clock (old unit tests) | 7 to 11 (test artefact: 11 frames at one time stamp) |

**Why legitimate reception needs more than 2.** The receiver time-stamps an event with the end of the *input block* it was decoded in, and
`ModemReceiver.feed` accepts blocks up to `MAX_BLOCK_S` = 0.25 s. All stream events of one block therefore share one stamp: a block holding
the first 6 frames makes frame 6 appear with ~0 s elapsed. 0.25 s / 40 ms = 6.25 slots, plus the integer truncation of the elapsed periods
and the first frame itself: **7 needed, 8 is the derived minimum** (`ceil(0.25/0.04) + 1`). The earlier setting **6 failed by one slot**:
the extended regression ("successive calls over any gap", two fading runs) and two unit tests fell below 7.

**Can it be reduced?** With 8, every test passes except one hand-built fixture whose events carry compressed time stamps (11 frames in
~0.1 s; real receivers cannot do that). A reduction from 12 to 8 would remove only 0.16 s of allowance. **Decision: unchanged at 12.** The four
slots of headroom cover decode latency and clock behaviour that nothing has measured on hardware (USB block jitter is characterised
nowhere: "not verified"); there is no evidence that a smaller number is safe on a Pluto and no benefit worth the risk. Pinned by
`test_air_slack_headroom.py` (measured need <= AIR_SLACK - 3; AIR_SLACK >= derived minimum + 3).

**Two more SDR faults found while writing the combined tests (fixed, `sdr/m17link_sdr/voice.py`):**
1. A trusted garbage number just *before* the start (0x7FFF) moved `first_fn` back across zero, so the call reported 32767 "lost lead" frames.
   A backward move now requires the number to be numerically below `first_fn` (no wrap) and inside the airtime room.
2. `frames_lead_missing` is INFERRED ("a call starts at frame 0"). A first heard number beyond `MAX_LEAD` (3125 = 125 s), e.g. a late entry at
   0x7FF0, is now reported as `frames_lead_missing = 0` with `lead_unknown = true`, not as 32752 lost frames (the Gateway refuses counts above 125 s).

## 2. Both protections together (real Gateway `edb2cf6`, `test_gateway_round7.py`, SYNTHETIC, mandatory)

| Case | Result |
|---|---|
| legitimate long calls 5 / 60 / 120 / 125 s (1600 mode) | unchanged duration, `rx_valid`, no clamp, `tail_unknown` false |
| stream beyond 125 s (140 s, 1600 mode) | Gateway clamps to <= 125 s, `span_clamped`, `tail_unknown` true |
| missing EOS | `tail_unknown` true, measured loss 0 (unknown tail is not zero loss) |
| interrupted stream, then receiver restart | two honest records: the first `tail_unknown`, the second complete |
| malformed numbers (untrusted, trusted 0x7FFF, three in a row) | record never longer than the call, valid |
| wraparound from 0x7FF0 | measured 0, duration exact, `lead_unknown` (not 32752 lost) |
| measured vs inferred | `loss.measured` = receiver-counted skips (3), `loss.inferred` = decoder estimate, `lost` = their sum; `evidence.receiver` keeps the receiver's own record untouched |
| lead loss | `loss.lead` separate from `measured` |
| 3200 mode, receiver bounds + Gateway 125 s cap | record never longer than the call and never beyond 125 s |

**Two defects in the Gateway head under test (reported to the Gateway session; I changed nothing in `gateway/`):**
* **GW-1 (found at edb2cf6; FIXED at 03efe8f, verified, SIMULATION)** `VoiceService.inbound` counts delivered frames as `len(frames) // geometry(mode)[1]` = bytes per *Codec 2* frame (8 B), but the receiver's
  `frames_span` counts 40 ms *stream* frames (16 B in 3200 mode). `n_frames` is doubled, `sanitize_rx` refuses every genuine 3200 count
  ("frames_span=75 but 150 frames were delivered"), `rx_valid` is false, `loss.measured` is `None` and `lost` is 0 although 4 frames were measured missing.
  1600 mode is correct. Strict-xfail test `test_3200_measured_loss_reaches_the_gateway_stats`.
* **GW-2** The same constant in the 125 s guard: `max_bytes = 3125 x 8 B` = 62.5 s in 3200 mode. A legitimate 64 s, 100 s or 125 s call is cut to
  62.48 s with `tail_unknown` forced true. Strict-xfail `test_3200_legitimate_100_s_call_is_not_truncated`. Both XPASS (fail loudly) when fixed.

## 3. Gateway `edb2cf6`: findings re-evaluated (nothing is reported against an older head)

Mandatory real tests: `M17LINK_REQUIRE_REAL=1 M17LINK_VGW_DIR=<gateway/ at edb2cf6>`, `sdr/tests/offline_integration`: all pass
(wrapper `vd_repeats`, ACK 0/1/2 and the Gateway's reaction, `text_crc`/`dst`, firmware-generated packets, host-owned ownership, signal metadata,
voice record, round-7 cases; the two GW defects are strict xfails).

| Item | Status at `edb2cf6` |
|---|---|
| G-3 voice loss in the record | **Closed in design**: validated `engine.stats.loss` (measured / inferred / lead / tail_unknown) and `evidence.receiver`; was broken for 3200 mode at edb2cf6 (GW-1), **fixed at 03efe8f and verified** |
| G-6 inflated call | Closed twice: the receiver's span bound (this repo) and the Gateway's 125 s guard + `sanitize_rx`; the guard was wrong for 3200 mode at edb2cf6 (GW-2), **fixed at 03efe8f and verified** |
| `vd_repeats` | Closed (`M17Demodulator(vd_repeats=)`, Pluto/split-SDR pass `report` when reliable is enabled and physical allowed) |
| ACK results 0/1/2, `text_crc`, VD `DST` | Closed on the SDR path; and now on the **DM32 host path** too (`radio/dm32`: `ack_result`, `text_crc`, `vd_repeat`, `reliable_owner` by capability bit 12) |
| Signal metadata | SDR path: `SignalReport` (dBFS, CNR; `rssi_dbm` None). DM32: RX_META captured read-only, `signal_quality=False` |
| DM32 voice RX/TX, position forwarding | Still **not implemented** (`rx_voice/tx_voice/rx_location=False`); blockers are firmware-side (F2, voice caps) per the Gateway roadmap |
| GET_DEVICE | Parsed by the Gateway (`devstatus.py`, 69/74-byte core); PR #53's 19 extra bytes are ignored (forward compatible, not consumed) |

## 4. DM32 vs Pluto: the actual firmware contract (PR #53, record v1, 93 bytes)

GET_DEVICE grew by appending: bytes 0-68 core, 69-73 ownership block (`ack_owner`, `link`, `link_why`, `host_role_lost`), **74-92 message identity
block**: `host_pkt_id`, `host_pkt_result` (8 QUEUED = handed to the TX pipeline, **not aired**; 6 REFUSED), `host_pkt_refusal`, `host_pkt_vd_type`,
`host_pkt_vd_id` (the host's own id, never renumbered; valid bit 7) and the latest receipt addressed to the radio: `rxack_result` (0 ok / 1 dup /
2 rejected, 0xFF none), `rxack_id`, `rxack_src`, `rxack_age_ms` (valid bit 8). It is read-only evidence: never "aired", never "delivered" except a
receipt for the message it names.

Consequences for the matrix: the DM32 now has a per-message *receipt* record at the radio (not per-reception signal data); the SDR path has the
equivalent as `ack` events with `wire_id`, `acked_id`, `result`, `vd_crc`, per heard ACK, with no 'latest only' limit. The SDR has no
equivalent of "queued in the radio" (it transmits what it is given and reports TX results to the caller). Field-by-field semantics and
provenance classes: [GATEWAY_FACING_SEMANTICS.md](GATEWAY_FACING_SEMANTICS.md). The matrix [BACKEND_INTEROPERABILITY_MATRIX.md](BACKEND_INTEROPERABILITY_MATRIX.md) is updated.

**F2 inbound position forwarding.** The firmware document `GATEWAY_REQUESTS_F1_F5.md` says F2 is "already in place" (a CRC-valid packet with
the channel CAN goes to port 1, RAW packets also to port 0; location VD is a RAW packet; `RX_META.location_vd` flags it). The Gateway roadmap says the
firmware profile does not forward location VD. I asked the firmware session which is true for `m17link-preview-next` and for RC1 images, what
the planned F2 interface is, whether the radio adds a timestamp/age to a forwarded packet, and whether `last_rx_age_ms` is measured at request time
(message sent; no reply at the time of writing: **open**). Until answered, the semantics in the table document are conditional on the RAW-packet path.

## 5. Offline corpus

`sdr/corpus/` (18 cases, generator + `expected.json` + README, `test_corpus.py`): clean/impaired text, retry pair, ACK 0/1/2 and impaired,
position v1 clean/impaired, SMS, voice clean / dropout / missing EOS / late entry / 1600 mode, silence and an unmodulated carrier. Expected
events, durations and metadata are recorded; IQ files are generated on demand (`--write-iq`, 26 MB). Synthetic only; no private recording.

## 6. Not verified

All hardware behaviour; the real USB block timing behind the 12-slot choice; RSSI calibration and units; UART latency; the F2 answer; PR #53 is
a draft/open PR (offsets taken from its document, not re-derived); the Gateway's fixes for GW-1/GW-2.
