# SDR integration dependencies (what the gateway needs from the SDR session, and what it does not duplicate)

The gateway uses the SDR session's code as installed (`m17link_sdr`, one copy only, vendored in the release) and copies
none of it. Owner of everything below: the SDR session (`sdr/`). The gateway session changes nothing in `sdr/` and does not
re-implement any DSP. Contract text: `sdr/docs/GATEWAY_INTEGRATION_CONTRACT.md` (v1.1 adopted; §9 / v1.2 in PR 32, open).

| # | Dependency | Status | Gateway side today |
|---|---|---|---|
| D-1 | Receiver choice, fallback, status (contract v1.1 §2a) | adopted | `[radio] receiver = "baseline"|"modem"`, fallback to `Decoder`, `health.modem.receiver_selection` |
| D-2 | `offset_total_hz` in decoder events | adopted | carrier offset reported from it |
| D-3 | **Permanent fix of the noise reference** | **open, SDR-owned** | none. The operator's lab found the broad reference (everything outside the AFC window up to 0.45 × the rate) gave a median +5.40 dB above the floor and **100 % of frames above 3 dB** (persistent false busy) at 200 kHz RF bandwidth, against −0.13 dB and 0.04 % with a local reference (18 to 35 kHz outside the window, 70 bins). The gateway does not copy that mask, and does not weaken the unknown-channel rule |
| D-4 | A supported way to select the noise-reference band | requested from the SDR session (message of 2026-12-17); not yet in the contract | a single pass-through config value will be added when the contract names it |
| D-5 | Extra diagnostics: reference bin count, reference median, fraction of frames above threshold, a gain-change flag | requested | `health.modem.afc` and `.activity` are surfaced as they are; new fields appear in `radio.json` and in the evidence archive without code changes in the gateway beyond a display |
| D-6 | Should a gain change count as a measurement discontinuity? (the AGC hypothesis) | open question to the SDR session | RX gain mode is configurable (`manual` in the oldsdr profile); the default stays `slow_attack` |
| D-7 | Telemetry v1 / SNR | adopted | SNR shown when RSSI is uncalibrated |
| D-8 | `pluto_iio` receive-only source and the sample-rate capability (PR 32, open) | not adopted; information | the gateway opens the Pluto once for RX and TX; do not run a `pluto_iio` process alongside it |
| D-9 | Behaviour of `ModemReceiver` and `ActivityDetector` at 1.2 MS/s | **unmeasured on hardware**; offline evaluation only | [SAMPLE_RATE_EVALUATION](../reports/SAMPLE_RATE_EVALUATION.md): SYNTHETIC |

## Rules the gateway keeps whatever the SDR session delivers

- Unknown, stale, inconsistent or failed channel reports inhibit transmission (G1). A better noise reference may make
  the channel *known* more often; it never makes an unknown channel transmit.
- The fallback goes only from the modem receiver to the baseline decoder, never the other way.
- Configuration the gateway exposes is a pass-through of the SDR session's own parameters, with the SDR default unchanged.
- Diagnostics are shown as the SDR session names them, so the two sessions use the same words.

## What to read when the false-busy symptom appears on the Pi

`radio.json` → `health.modem.activity` (state, `measurement_age_s`, `busy`), `health.modem.afc` (`noise_floor_dbfs`,
`cnr_est_db`, `clip_fraction`), the RX gain mode in the configuration, and `receiver.json` from `collect-evidence.sh`.
Send them to the SDR session with the time. Do not change the mask, the thresholds or the gain mode mid-test.

## D-10 Passband noise-floor estimator (SDR branch `feature/sdr-passband-noise-floor`, head `7d11f11`, not yet in develop)
SYNTHETIC claims by the SDR session; the gateway only forwards and displays them. The SDR session owns the DSP.
- Config `[radio] floor_estimator = "default" | "passband" | "wide"` (default `"default"`: nothing is passed, the SDR default
  applies). If the installed `m17link_sdr` has no such parameter the request is ignored and `receiver_selection.floor_estimator.note`
  says so (visible, not silent). Use `"wide"` once for the operator's A/B against the old behaviour.
- The gateway calls `notify_gain_change()` after an `rx_gain_db` write through the config API (guarded; no-op if absent).
  At device open the receiver is created after the gain is set, so no call is needed.
- `counters()["afc"]` now carries `floor_reliable`, `floor_reference_bins`, `floor_correction_db`, `floor_resets`,
  `floor_estimator`, `gain_notifications`. Unexpected `floor_resets` (more than the `gain_notifications` count) should be
  logged by the operator in evidence collection (a broadband interferer can look like a gain step).
- `floor_reliable == False` makes the SDR report the channel UNKNOWN, which the gateway treats as G1 (no transmission).
  Nothing in G1 was weakened.
- Verified (HOST): gateway suite on develop's `sdr/`; the SDR-dependent tests (66) also pass against the PR #34 branch tree (`3a73d6b`). The SDR session's contract v1.3 (§10) names the same key, `radio.floor_estimator`. `afc.floor_resets_unexplained` = `floor_resets` minus the resets the gateway caused. Hardware: not verified (PL-17 stays open).
