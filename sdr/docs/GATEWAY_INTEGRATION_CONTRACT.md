# SDR modem ↔ gateway integration contract (v1)

Status: **IMPLEMENTED, SYNTHETIC_VERIFIED, HOST_VERIFIED**. Not HARDWARE_VERIFIED: no Pluto has run this code.
Owner of this side: the SDR modem session (`sdr/`). Owner of the other side: the gateway session (`gateway/`, PR
`feature/gateway`). This document only describes interfaces. The gateway decides whether and when to adopt them;
nothing in `gateway/` was changed by this branch.

## 1. What the gateway gets

| Need | Today in `feature/gateway` | Offered by `m17link_sdr` 0.5.0 |
|---|---|---|
| IQ → validated text/location | `Decoder` (inside `M17Demodulator`) | `ModemReceiver`: same constructor, callbacks and message objects as `Decoder`, plus AFC (±8 kHz) and a 6 kHz channel filter |
| IQ → voice | `M17Demodulator` concatenates stream payloads | `VoiceAssembler`: frames placed by frame number (FN); missing, duplicate and untrusted frames counted; late entry continues a stream |
| Channel busy | `bool(dec._rf_on)`, `None` → the scheduler treats it as clear | `ActivityDetector.busy()`: always a bool; UNKNOWN, stale (>2 s), energy, M17 or other activity → busy |
| Signal report | `level_dbfs`, `above_floor_db` | the same fields, plus `snr_db` (estimated CNR); `rssi_dbm` stays `None` until calibrated |
| Telemetry | — | `m17link.sdr.telemetry.v1` snapshot, each metric tagged measured / estimated / reference / hardware / unsupported |
| TX IQ | `M17Modulator` + hard on/off padding | `modem_tx.shape()` / `M17Transmitter`: raised-cosine ramp, back-off, airtime limit (samples only, never transmits) |
| Frequency correction | `rx_lo = f − lo_offset + rx_corr`, `tx_lo = f + tx_corr` | `calibration.CalibrationProfile` with the same sign convention (§6) |
| Packaging (K18) | `_paths.py` adds `sdr/` to `sys.path`; release copies `sdr/m17link_sdr` | `sdr/pyproject.toml`: `pip install ./sdr` (`m17link-sdr`) |

## 2. Minimal drop-in (receive path only)

In `gateway/vgw/m17link_vgw/radio/modem.py`, `M17Demodulator.__init__`:

```python
# before
from m17link_sdr.decoder import Decoder
self.dec = Decoder(rate, offset_hz, label=label, frequency_hz=frequency_hz, on_message=self._msg,
                   on_event=self._event, on_location=self._loc)
# after
from m17link_sdr.modem_rx import ModemReceiver
self.dec = ModemReceiver(rate, offset_hz, label=label, frequency_hz=frequency_hz, on_message=self._msg,
                         on_event=self._event, on_location=self._loc)
```

**Second line, required since gateway `141430a`.** `M17Demodulator._event` keeps a median of each event's `offset`
as `carrier_offset_hz`, the received station's offset from the channel. Behind the AFC, `offset` is only the residual
after de-rotation. `ModemReceiver` therefore adds `offset_total_hz` (the applied AFC correction + the residual) and
`afc_hz` to every event that carries an offset. Read the total:

```python
# radio/modem.py, M17Demodulator._event
self._offsets.append(float(d.get("offset_total_hz", d["offset"])))   # works with Decoder and ModemReceiver
```

Evidence (HOST, SYNTHETIC; scratch worktree of `origin/feature/gateway` @ `68d63a0`, not committed):

- **The gateway's unit and integration tests** (`gateway/tests/unit`, `gateway/tests/integration`, not the browser
  scenarios) pass 257/257 with both lines changed, and 257/257 without any change.
- **With only the first line, 3 tests fail:** `test_carrier_offset_is_measured_not_applied[0, 3600, −2500]`. With a
  −4000 Hz station, the gateway reported `carrier_offset_hz` = 1 Hz. That is the reason for the second line.
- With both lines, `M17Demodulator(1e6, 1e5, …)` decoded a Hebrew SMS ("שלום מהטלגרם") at CNR 12 dB with a **5 kHz**
  frequency error, `SignalReport(level_dbfs=-9.4, above_floor_db=12.0)`. The unchanged `Decoder` decodes 0 % at
  |CFO| ≥ 5 kHz in the CFO sweep.
- `sdr/tests/test_modem_core.py::test_events_carry_the_total_carrier_offset` guards `offset_total_hz`.

`ModemReceiver` provides `feed`, `flush`, `close`, `discontinuity`, `retune`, `_rf_on`, `stages`, and the same
`on_message`/`on_event`/`on_location` payloads. `M17Demodulator._event` keeps working unchanged.

## 2a. Receiver selection, default and fallback (contract v1.1)

**Final integration contract** (agreed scope for the gateway session; the gateway owns the change):

| Item | Contract |
|---|---|
| Default | `baseline` (`Decoder`). `ModemReceiver` is **opt-in** until SDR-PL-01…05 pass on real hardware. It must not become the unconditional default before then. |
| Switch | One configuration value, e.g. `[radio] receiver = "baseline" \| "modem"`. Read at start-up; no hot switch needed. |
| Required lines with `modem` | Both lines of §2: the constructor, and `offset_total_hz` in `_event`. |
| Fallback | If `ModemReceiver(...)` raises, or its `feed()` raises at run time, build a `Decoder(rate, offset_hz, **same kwargs)` and feed it the **same** block again. Log one `RECEIVER_FALLBACK` event (requested, active, reason, offset). Never fall back the other way. |
| Status | Report `receiver: {requested, active, fallbacks, last_fallback}` wherever the gateway shows radio status. |
| Imports | Unchanged: `m17link_sdr.sources`, `decoder.Decoder`, `decoder.lsf_fields`, plus `modem_rx.ModemReceiver` when opted in. The release keeps vendoring `sdr/m17link_sdr` only. |
| Not in scope | Telemetry v1, `ModemSession`, TX shaping, calibration profiles (§3–§6 stay offers, not requirements). |

The reference implementation is `m17link_sdr.runner.ReceiverRun` (`--receiver baseline|modem`, `_fallback()`,
`status()["receiver"]`), tested by `sdr/tests/test_runner_fallback.py` (constructor failure, run-time failure, default,
modem active). A minimal gateway version, in `M17Demodulator` (a sketch: attribute names are illustrative, not the gateway's):

```python
def _make_rx(self, kind):
    kw = dict(label=self.label, frequency_hz=self.frequency_hz, on_message=self._msg, on_event=self._event,
              on_location=self._loc)
    if kind == "modem":
        try:
            from m17link_sdr.modem_rx import ModemReceiver
            self.receiver_active = "modem"
            return ModemReceiver(self.rate, self.offset_hz, **kw)
        except Exception as e:                       # noqa: BLE001 - any failure falls back
            self._fallback(f"init: {e!r}")
    self.receiver_active = "baseline"
    return Decoder(self.rate, self.offset_hz, **kw)

def feed(self, iq):
    try:
        self.dec.feed(iq)
    except Exception as e:                           # noqa: BLE001
        if self.receiver_active != "modem":
            raise
        self._fallback(f"feed: {e!r}")
        self.dec = self._make_rx("baseline")
        self.dec.feed(iq)
```

**Adopted** by the gateway session on `feature/gateway` @ `eb87aa6` (HOST/SYNTHETIC, not yet in `develop`). The key is
`[radio] receiver`, with `baseline` as the default. The status is reported as `health.modem.receiver_selection`
= {requested, active, fallbacks, last_fallback, name}. Fallback covers constructor failure, a missing module and a
run-time `feed()` failure. `rx_rf_bandwidth_hz` and `tx_rf_bandwidth_hz` stay at 200 kHz, are configurable, and
`check-config` notes a channel near the filter edge. The gateway session reports its suite at 371 passed.

Acceptance on the gateway side (its own tests): default `baseline` with no behaviour change (the 257/257 run above);
with `modem`, the `carrier_offset` tests pass; a monkeypatched failing `ModemReceiver` falls back and still decodes.

## 3. Recommended integration (receive path)

Use `m17link_sdr.modem.ModemSession` instead of `M17Demodulator`'s own voice assembly:

```python
from m17link_sdr.modem import ModemSession, to_rx_frame_kwargs
sess = ModemSession(rate, lo_offset_hz, on_event, label="LIVE", frequency_hz=f, telemetry_every_s=5.0,
                    source={"kind": "pluto", "uri": uri}, hw_stats=lambda: {...})
def on_event(ev):                     # schema m17link.sdr.event.v1
    kw = to_rx_frame_kwargs(ev)       # None for activity / telemetry events
    if kw: rx_queue.put(RxFrame(**kw))
```

A complete runnable example (SYNTHETIC IQ, no gateway import) is in `sdr/examples/gateway_adapter.py`. Example
documents are in `sdr/examples/events_example.json` and `sdr/examples/telemetry_example.json`.

### 3.1 Events (`m17link.sdr.event.v1`)

Every event has `schema`, `type`, `label` (`LIVE` | `SYNTHETIC` | `FILE_REPLAY` …), `time` (UNIX wall time) and
`signal_time_s` (seconds of IQ since the session started).

| `type` | Fields | RxFrame mapping |
|---|---|---|
| `packet` | `kind` (`sms`, `vd_packet`, `vd_stream`), `src`, `dst`, `can`, `text` (strict UTF-8), `payload_hex`, `vd_id`, `vd_ack_requested`, `message_id`, `signal`, `rf.cfo_hz`, `rf.frequency_hz`, `rf.sync_error` | `kind="text"` |
| `location` | `kind`, `src`, `protocol`, `location`, `vd_id`, `signal` | `kind="location"` |
| `voice` | `src`, `dst`, `mode` (3200/1600), `can`, `codec_hex` (gaps filled), `fill` (per-slot `ok`/`repeated`/`muted`), `stats` | `kind="voice"`, `voice_frames`, `voice_mode` |
| `activity` | `state`, `busy`, `confidence`, `since_signal_s`, `measurement_age_s` | — |
| `telemetry` | `telemetry` (a `m17link.sdr.telemetry.v1` document) | — |

`simulated` in the mapping is `label != "LIVE"`. `raw_id` is the decoder's message id (text) or
`voice:<src>:<ms>`.

### 3.2 Voice

- Frames are placed by FN. A missing frame keeps its 40 ms slot.
- `conceal` (session argument) fills a missing slot:
  - `repeat_then_mute` (default): one repeat, then silence.
  - `mute`.
  - `drop`: removes the slot and changes the timing; use it only for diagnostics.
- An untrusted frame (LICH or FEC not trusted by the core) is never mixed into the audio by default.
- A stream ends on EOS, EOT, a new LSF with a different src/dst/mode, or no frame for 0.6 s of signal time.
- **Known gateway behaviour this fixes:** `M17Demodulator` concatenates payloads in arrival order, so a lost
  frame shortens the audio and a duplicate repeats it.

### 3.3 Channel busy (TX gate)

`ModemSession.channel_busy()` returns `True` unless the last measurement (at most 2 s old) classified the channel
as IDLE.

- Raw spectral evidence is 4 ms segments of in-channel energy against a learned floor.
- States: `UNKNOWN`, `IDLE`, `ENERGY_DETECTED`, `M17_DETECTED` (sync or a valid LSF/packet/stream frame within
  0.5 s), `OTHER_ACTIVITY` (energy for ≥ 0.25 s without M17 sync).
- **Contract:** never return `None` for "don't know".
  - `feature/gateway`'s scheduler treats `None` as clear.
  - `PlutoBackend.channel_busy` returns `None` when the demodulator is not running.
  - Both should be changed on the gateway side so that unknown means busy (or "not allowed").
- Thresholds were not tuned on a real channel. Validation step: SDR-PL-07.

### 3.4 Signal report and telemetry semantics

| Field | Meaning | Kind |
|---|---|---|
| `level_dbfs` | peak 12.5 kHz channel power during the last burst, dB re the receiver's full scale (1.0 for the sample stream; the Pluto backend scales by 2^11) | measured |
| `above_floor_db` / `snr_db` | median burst CNR in 12.5 kHz, from the spectral floor outside the channel | estimated |
| `rssi_dbm` | always `None`; no calibrated power reference exists | unsupported |
| `fec_corrected` | Viterbi corrections where the core reports them | measured |
| `cfo_hz` (telemetry, `rf.cfo_hz`) | AFC correction + residual from the sync fit | estimated |

SYNTHETIC check: the CNR estimate was 14.9 dB for a true 15 dB, and the CFO estimate was 3607 Hz for a true
3600 Hz.

## 4. TX path (samples only; the gateway owns keying and safety)

`m17link_sdr.modem_tx` never opens a device.

`shape(z, rate, ramp_ms=2, pad_s=0.05, backoff_db=1)`:
- Extends the carrier into the padding by `ramp_ms` and applies a raised-cosine ramp, so the preamble keeps its
  full amplitude.
- Scales to −1 dBFS peak.

Measured with the waveform analyzer (SYNTHETIC, 1 MS/s):
- Energy beyond ±12.5 kHz: −43.8 dBc without a ramp, −72.7 dBc with a 1–5 ms ramp.
- Every variant still decodes.

The gateway's `_iq_for()` (since `141430a`: one preallocated array, 50 ms of zeros on each side, `fm_iq(out=…)`) can call `shape()` in place of its zero padding, or apply the same raised-cosine ramp to the first and last 2 ms of the modulated part in place. Then it multiplies by `TX_SCALE` as
today; `shape()` already applies the back-off, so the gateway's 0.5 factor should be reviewed so the back-off is
not applied twice. Keying, `tx_enabled`, arming, LO power-down and attenuation stay on the gateway side.
`hw/halfduplex.py` describes the state machine the SDR layer expects, but does not replace the gateway's.

## 5. Packaging (gateway K18)

- `sdr/pyproject.toml` defines `m17link-sdr` with version `m17link_sdr.__version__` and dependency `numpy>=1.24`.
- Extras: `[sdk]`, `[pluto]` (pyadi-iio, pylibiio), `[testing]`, `[benchmark]`, `[plotting]`.
- Clean-venv install verified (HOST).
- **Shadowing (observed):** when `m17link-sdr` is pip-installed, it shadows the checkout copy that `_paths.py`
  adds. `m17link-sdr doctor` lists every copy on `sys.path`. Install one copy per environment: the release's
  vendored copy **or** the package.

## 6. Frequency-correction sign convention

- `rx_correction_hz` is **added** to the RX LO. A receiver that hears a known carrier at `+e` Hz needs
  `rx_correction = +e`: tuning higher brings the carrier back to the centre.
- `tx_correction_hz` is added to the TX LO. A transmitter measured `+e` Hz high needs `tx_correction = −e`.
- `calibration.profile_from_report` follows this convention, and its unit test models the LO and checks that the
  error cancels.
- The +3600 Hz once seen on one lab Pluto is **not** a default anywhere in `m17link_sdr`. A profile is
  per-device (model plus serial) and is never written to the device.
- `apply_profile` refuses to stack a profile on a configuration that already holds a correction (`DoubleCorrection`).
- With AFC on, a small residual (≤ 8 kHz) no longer breaks reception. The correction still matters for TX and for
  the channel filter's centring.

## 7. Pluto RF bandwidth

The gateway sets `rx_rf_bandwidth = 200 kHz` with the channel 100 kHz from the LO. That puts the channel at the
analog filter's edge. `hw.pluto.validate()` reports a problem when `rf_bandwidth_hz < 2·(|lo_offset| + 7 kHz)` (214 kHz here). The default
in `hw/pluto.py` is 400 kHz. Not measured on hardware (SDR-PL-04).

## 8. Versioning

- The event schema (`m17link.sdr.event.v1`), the telemetry schema (`m17link.sdr.telemetry.v1`) and the
  calibration schema (`m17link.sdr.calibration.v1`) change only by adding fields.
- Removing or renaming a field creates `v2`, and `v1` stays readable for one release.
- `telemetry.validate(doc)` returns a list of problems (empty when valid).

## 9. Pluto through pyadi-iio (operator-validated lab paths; contract v1.2, additive)

Operator-reported facts (not verified by the SDR session; see [PLUTO_IIO_RECEPTION.md](PLUTO_IIO_RECEPTION.md)): on a single
ADALM-PLUTO Rev.C (fw v0.32) and a Pi 5, laboratory scripts received 10/10 Hebrew messages at 1 MS/s through pyadi-iio and
transmitted a single physical burst that a DM32 received; both directions were run **separately**.

For the Gateway (additive, nothing removed):
1. `source = "pluto_iio"` is the pyadi-iio receive source (receive-only HAL; `pluto` stays SoapySDR). Keys: `pluto_uri`,
   `pluto_gain_mode`, `pluto_buffer_samples`, plus the existing `sample_rate`, `lo_offset_hz`, `bandwidth_hz`.
2. `hw.pluto.capabilities()["sample_rate"]` may carry `reported_min` and `source = "reported+fir(api)"`: the device's listed
   minimum (2 083 333 S/s) is a driver report, not the limit, because the pyadi-iio setter loads a decimating FIR. The lowest
   rate the Python API accepts is **521 000 S/s** (`api_min`); the hardware's theoretical 65 105 S/s is not reachable through it
   and must not be advertised. Only 1 MS/s is physically verified (`verified_rates`). Read the rate back after setting it.
3. Single device, both directions: open the Pluto once with `PlutoRadio` (not `rx_only`) under `halfduplex`. `rx_only=True` is
   for RX-only processes and refuses `arm()`.
4. Safety is unchanged: no TX without the Gateway's `tx_enabled`, arming, dummy-load procedure and the operator's licence.
   Continuous half-duplex and the production Gateway application on the Pi are **not validated**.

## 10. Noise-floor reference and channel-activity diagnostics (contract v1.3, additive)

Why: [NOISE_FLOOR_ESTIMATOR.md](NOISE_FLOOR_ESTIMATOR.md). SYNTHETIC/HOST evidence; not verified on hardware.

* **Config:** `ModemReceiver(floor_estimator="passband" | "wide")`, default `"passband"` (`"wide"` = the original wide
  reference, for A/B only). There is no manual reference band: the reference follows the measured passband. Pass one value
  through (the gateway names it `radio.floor_estimator`, values `default`|`passband`|`wide`; `default` passes nothing).
* **Diagnostics** in `ModemReceiver.m` (alongside `noise_floor_dbfs`, `cnr_est_db`, `clip_fraction`): `floor_estimator`,
  `floor_reliable`, `floor_reference_bins`, `floor_correction_db`, `floor_resets`. Detail in `rx.fe.ref.info`
  (`reasons`, `fit_rms_db`, `sides_db`).
* **Safety semantics:** `floor_reliable=False` makes `ActivityDetector` report UNKNOWN, so `busy()` is True. IDLE is never
  reported without a reliable floor. The gateway's unknown-channel TX inhibition is unchanged.
* **Gain changes:** call `rx.notify_gain_change()` immediately after any gain or gain-mode write. It resets the floor,
  the reference and the AFC background and the channel reads UNKNOWN for about 0.13 s. A common-mode step of more than
  4 dB for 3 segments does the same automatically. An increment of `floor_resets` that the gateway did not cause is worth logging.
* `ActivityDetector(min_energy_segments=2)`: energy needs two consecutive energetic segments (8 ms at 1 MS/s).

## 11. Reliable messaging interface and receiver fixes (contract v1.4, additive)

* New: the `ack` event, `vd_dst`/`vd_crc`/`vd_repeat` on `packet`, opt-in `vd_repeats="report"`, `modem_tx.vd_text_wire`/`vd_ack_wire`
  and `M17Transmitter.vd_text`/`vd_ack` (R-SDR-1, R-TX-1). The SDR layer is never a retry owner. Full text:
  [RELIABLE_MESSAGING_INTERFACE.md](RELIABLE_MESSAGING_INTERFACE.md).
* Fixed (IR-S4-8): a digital-zero gap (or any silence the next burst's skirts outshine) no longer makes the level-step relearn fire in
  the middle of the next call's preamble. The second call is no longer lost. See [NOISE_FLOOR_ESTIMATOR.md](NOISE_FLOOR_ESTIMATOR.md) §6.
* Fixed: a steady non-M17 carrier longer than ~1 s no longer leaves the channel falsely BUSY for the rest of the session (the
  AFC's adopted background was a single noisy periodogram). Detection during the carrier is unchanged: never IDLE while it is on air.
* `floor_resets` and `afc_background_adopted` remain the counters to log.

## 12. Interop fixes and voice loss metadata (contract v1.5, additive)

* `ModemReceiver(on_ack=..., vd_repeats=...)` are now **named** parameters (a Gateway-side `inspect.signature` probe could not see them
  inside `**decoder_kw`). Behaviour unchanged for existing callers.
* `VoiceStream.stats()` gains `frames_lead_missing`, `tail_unknown`, `frames_lost_min`, `frames_implausible`; `frames_missing` can no
  longer be inflated by a corrupted frame number (bug fixed). `modem.voice_loss_evidence(event)` is the G-3 hand-over.
  See [VOICE_LOSS_METADATA_G3.md](VOICE_LOSS_METADATA_G3.md).
* `ModemReceiver.feed` processes blocks longer than 0.25 s in slices (a whole file in one block used to lose frames).
* Backend comparison with the DM32 KISS path: [BACKEND_INTEROPERABILITY_MATRIX.md](BACKEND_INTEROPERABILITY_MATRIX.md).

## 13. Round 6 (contract v1.6, additive, no new field)

* `VoiceAssembler` bounds the frame-number span by the signal time elapsed since the first placed frame (+ `AIR_SLACK` = 12 slots) and never stores
  a frame outside the span: a corrupted number cannot lengthen a call or grow memory (G-6). Loss fields are unchanged and honest.
* Gateway `32a04ce` now consumes `vd_repeats`, `text_crc`, `vd_dst` and `voice_rx`; what it still omits is listed in
  [ROUND6_RECEIVER_AND_GATEWAY.md](ROUND6_RECEIVER_AND_GATEWAY.md) §2. The SDR layer remains a non-owner of retries and receipts.
