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
* DM32: the location VD is a RAW packet on port 0/1 (CRC-valid only, CAN must match) and the same SDK decoder applies; whether the *radio*
  forwards it is an open question to the firmware session (the firmware doc says "already in place", the Gateway roadmap says "F2 not
  forwarded"; see ROUND7 doc §4). `RX_META.location_vd` only says that one was heard.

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
SDR: `eos_seen` false. DM32: a **0-byte stream frame** (signal lost before EOS, or TX underrun) marks an abnormal end: MEASURED that it ended
abnormally, count unknown. A record with `tail_unknown` must not be summarised as "complete".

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

## 7. Timestamp provenance

| Source | Meaning |
|---|---|
| `sdr_block_clock` | SDR event time: host wall clock advanced by the sample count; events of one input block share a stamp (<= 0.25 s); USB jitter not characterised |
| `host_arrival` | DM32 path: the host stamps on arrival after UART/KISS latency (unknown) |
| `radio_age_relative` | `last_rx_age_ms`, `rxack_age_ms`: age at the radio when the *request was answered*; host request latency adds to it; no absolute time |
| `sender_declared` | position `fix_time`: GPS time stated by the sender |

Rules: `rx_time` is HOST/SDR clock and is never a fix time; do not order or compare receptions across backends to better than about a
second; never convert `last_rx_age_ms` into a wall time without saying that it was derived at request time.
