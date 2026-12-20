# Gateway-facing semantics for two backends (Pluto SDR path, DM32 over KISS)

Proposal for the fields a Gateway shows or acts on, so that the same word means the same thing whichever radio produced it.
Evidence label: **DOCUMENT/CODE REVIEW** (firmware contract `docs/protocol/GATEWAY_SESSION_V1.md` of the open PR #53 at `38419af`,
`KISS_INTERFACE.md` and `GATEWAY_REQUESTS_F1_F5.md`; Gateway `edb2cf6`; SDR code). Nothing was run on a radio. **Not verified on hardware.**

Provenance classes (every value carries one):

| Class | Meaning | Example |
|---|---|---|
| **MEASURED** | observed by this device on this reception | level in dBFS, a skipped frame number, `channel_busy` |
| **DECLARED** | carried in the payload by the *sender*; the receiver checks format and CRC only | latitude/longitude, a fix time, the message id |
| **DERIVED** | computed from measured values by a documented rule | CNR estimate, `quality` 0..100, activity state |
| **INFERRED** | rests on an assumption the receiver cannot check | "the head of the call was lost" (a call starts at frame 0) |
| **HOST** | stamped by the host that read it | arrival time over UART/USB |

## 1. Position: source and validity

* A position is **DECLARED** by the transmitting station. The receiver validates the format (length, range of lat/lon) and the packet CRC; it
  does not and cannot validate that the position is true. Nothing is ever estimated from signal strength.
* **VD location v1** (11 B) carries latitude, longitude, altitude (with a valid bit) and flags: **no fix time and no source**. Gateway view:
  `fix_time = null`, `position_source = null` ("unknown"), never "current GPS position". LSF META GNSS: the same, no time field.
* **Format B** (16 B: fix time, source GPS / fixed / DMR / other / host, dimension) is host/simulation only; no firmware sends it. Only a source
  `gps` or `host` with a fix time is a *live fix*; a typed-in `fixed` position is never a GPS fix.
* **Validity of a reception** (separate from validity of a position): `src` valid only if the LSF CRC passed; a failed CRC is a diagnostic
  candidate, never a position.
* Receive time of a position is its own field (section 7); it is not a fix time.
* DM32: the location VD is a RAW packet on port 0/1 (CRC-valid only, CAN must match) and the same SDK decoder applies. The firmware session
  has confirmed (Round 8, per the owner) that F2 forwarding already exists at the KISS level, and PR #59 (`docs/protocol/INBOUND_POSITION.md`,
  `m17link.position_rx`) is the read-only host interface for it; the Gateway's own DM32 path (`_on_vd_location`) decodes the same v1 body.
  `RX_META.location_vd` only says that one was heard. Details and open firmware answers: ROUND8 doc §2.
* **`fix_valid` is not a measurement.** VD v1 has no fix flag. The legacy `m17link.location.v1` event (and the Gateway DM32 path) keep
  `fix_valid = true` for a v1 position (the map's contract); PR #59's `InboundPosition` says `fix_valid = None`, `fix_basis = not_carried`;
  the SDR event simply has no such field. All three mean the same thing: *a position was declared, nobody verified a fix*. A consumer that
  needs honesty must read `fix_time`/`fix_basis`, not `fix_valid`.

## 2. Source station identity

* **Source = LSF SRC** of a CRC-valid transmission (MEASURED at the link layer, DECLARED by the sender: M17 is unauthenticated). Never taken
  from the message body. Destination = LSF DST; for a VD ACK the VD `DST` is the station being acknowledged.
* ACK: `src` is the station that acknowledged, `ack_for` the message id it names, `ack_result` 0 ok / 1 duplicate / 2 rejected. An ACK is
  evidence of **receipt by that station**, not of airing or of reading.
* `GET_DEVICE.last_rx_src` is the latest LSF source the *radio* heard (any destination, matching CAN): device telemetry, **not** a message
  identity; `rxack_src`/`rxack_id` (93-byte record) identify a receipt addressed to this radio. They never replace the per-message fields.
* Neither backend can authenticate a callsign; a Gateway must not treat `src` as proof of identity.

## 3. Voice frame loss (measured vs inferred)

| Field | Pluto SDR path | DM32 over KISS |
|---|---|---|
| Interior lost frames | **MEASURED**: frame numbers skipped inside the span (`frames_missing`), valid only if the span passed the plausibility and airtime bounds | **DERIVED**: gaps in the FN of the forwarded port-2 frames |
| Frames before the first heard one | **INFERRED** (`frames_lead_missing`; "a call starts at 0"); `lead_unknown` when the first number is beyond 125 s | not available |
| Frames after the last heard one | not countable: see section 4 | not countable |
| Doubtful frames | **MEASURED**: `frames_untrusted` (kept apart, not in the audio) | not reported |
| Implausible numbers | **MEASURED**: `frames_implausible` (rejected, not stored) | not reported |
| Cumulative errors | receiver counters | `GET_DEVICE` `err_untrusted`, `err_ring_drops`, ... since power-up: **MEASURED, not per call** |

Gateway rule: show `measured` and `inferred` as separate numbers (the Gateway head already has `loss.measured` / `loss.inferred` / `loss.lead`);
`lost = measured + inferred` is a convenience, never "exact" unless `tail_unknown` is false.

## 4. Unknown tail

`tail_unknown` is true when the end-of-stream frame was not heard. The number of frames lost at the end is then **unknown, not zero**.
SDR: `eos_seen` false (the cause, lost signal or interruption, is not known either). A record with `tail_unknown` must not be summarised
as "complete".

DM32 (firmware session's written answer, Round 8; source-read, **not executed on a radio**): a **0-byte KISS stream frame is the end-of-reception
marker for every kind of call end** (EOT, loss of lock, a new LSF pre-empting the call, a LICH change), not only for a loss. So:

| DM32 observation | Gateway-facing meaning | Class |
|---|---|---|
| last forwarded frame has EOS, then the 0-byte frame | normal end, `tail_unknown = false` | EOS DECLARED by the sender, end MEASURED |
| 0-byte frame with **no** EOS frame before it | `tail_unknown = true`; cause (lost signal / pre-empted) not known | end MEASURED, cause INFERRED |
| frame-number gap between forwarded frames | missing frames, **not necessarily lost on air**: frames the radio judged untrusted are not forwarded and a full ring drops records | INFERRED |
| no 0-byte frame at all | do not conclude anything from its absence: with CAN squelch on the marker may not be sent (firmware caveat, unconfirmed) | Not verified |

A DM32 backend that one day delivers voice must therefore set `tail_unknown` from "no EOS before the end marker", use a silence timeout as a
second end condition, and keep gap counts in the *inferred* bucket. The SDR path counts a frame-number gap as measured only because the SDR
sees every demodulated frame; the radio filters before it forwards.

## 5. RSSI versus relative signal measurements

| Value | Pluto path | DM32 path | Comparable? |
|---|---|---|---|
| Level | `level_dbfs`: MEASURED, relative to converter full scale, depends on gain; not dBm | `RX_META.rssi_dbm` i8, last 20 ms sample, MEASURED by the radio, calibration unknown | **No** |
| Quality | `snr_db` / `above_floor_db`: **DERIVED** CNR estimate of the burst | `quality` 0..100 **DERIVED** from Viterbi corrections, only at stream end | **No** |
| Absolute power | `rssi_dbm = None` until a calibration exists | present only with bit 10 and a declared gateway role | n/v |

Gateway rule: `signal.rssi_dbm` only when the *backend states* it is dBm; keep `level_dbfs`, `snr_db` and `quality` in their own fields with a
`source` ("sdr_iq" / "dm32_rx_meta"). A map or "best station" ranking must not mix sources.

## 6. Channel activity

SDR: `ActivityDetector` state IDLE / ENERGY_DETECTED / M17_DETECTED / OTHER_ACTIVITY / UNKNOWN with a measurement age: **DERIVED** from IQ.
DM32: `channel_busy` (squelch open **or** M17 call) and `rx_active` (M17 call), valid only with their valid bit (status extension valid
0x20; `GET_DEVICE` flags bits 2 and 3 with valid bit 1): **MEASURED** by the radio, 20 ms sampling plus host poll. Common Gateway
vocabulary: `idle`, `busy_m17`, `busy_other` (SDR only), `busy` (DM32 cannot tell which), `unknown`. **Unknown is busy** for listen-before-talk.
The DM32 cannot identify non-M17 energy; the SDR cannot see the radio's squelch.

## 7. Timestamp provenance (three different times, never merged into one field)

| Time | Who made it | Fields | Provenance | Meaning |
|---|---|---|---|---|
| **Host reception time** | the machine running the Gateway / SDR code | `RxFrame.rx_time`, PR #59 `received_time_utc` (+ `received_basis = host_clock`) | HOST (derived) | when *this host* learned of the reception. SDR path: host wall clock advanced by the sample count (`sdr_block_clock`; events of one input block share a stamp, <= 0.25 s; USB jitter not characterised). DM32 path: wall clock at KISS/UART delivery (`host_arrival`; UART and radio latency unknown) |
| **Firmware observation time** | the radio | `last_rx_age_ms`, `rxack_age_ms` of `GET_DEVICE` (PR #53); no absolute time exists, and a forwarded packet carries none | MEASURED at the radio, **relative age only** | per the firmware session's written answer (source-read, not executed): the radio stamps `hal_millis` when it receives an LSF or CRC-valid packet (receipts: a CRC-checked ACK addressed to this radio) and the record holds `now - stamp` at the moment GET_DEVICE is answered. Cable and host latency are **not** included; wall time is DERIVED as `host_receive_time - host_request_time + age` with that latency as uncertainty. `0xFFFFFFFF` = unknown; modulo 2^32 ms, meaningful below ~49 days |
| **GPS fix time** | the sender's GPS | position `fix_time` / `fix_time_utc` (+ `time_basis = sender_claimed_utc`) | DECLARED by the sender | when the sender says the fix was taken. **VD v1 and LSF META GNSS carry none** (`null`, `not_carried`); VD format B (host/simulation only) carries it. Not validated; a typed-in position is not a fix |

Rules:

* `rx_time` is a HOST time; it is never a fix time and never a radio time stamp. A position's age before it reaches the map is `now - rx_time`
  at best (no fix time exists to count from); the Gateway marks this (`fix_known` false).
* Do not order or compare receptions across backends to better than about a second.
* The SDR block clock and the DM32 delivery time are *different kinds of host time*; the corpus comparison
  (`sdr/corpus/compare_backends.py`) lists `rx_time` as an expected, explained difference.
* PR #59 (`PositionReceiver`) keeps the same three-way split for positions: `received_time_utc` (host), `fix_time_utc` (sender claim, VD
  v2 only). It has no field for the firmware observation time; if the firmware provides one, it should be a separate `radio_age_ms` with
  an `age_basis`, not merged into either of the others.
