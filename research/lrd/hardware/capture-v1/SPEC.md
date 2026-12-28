# LRD-CAPTURE-V1

The offline exchange format between LRD-S1 (hardware) and LRD-S2 (signal lab): what a DM32 receiver's discriminator gave, exactly.
**Owner: LRD-S1. Frozen at version `lrd-capture-v1`:** a change of meaning gets a new version string, never a silent edit.

This is a file format. How the samples leave the radio is another matter ([TRANSPORT_FEASIBILITY.md](../TRANSPORT_FEASIBILITY.md));
nothing of that wire protocol is visible here.

## 1. A capture is a directory with two files

| File | Content |
|---|---|
| `capture.json` | UTF-8, one JSON object, the fields of section 3. Schema: [capture.schema.json](capture.schema.json) |
| `capture.raw` | the samples and nothing else: signed 16-bit little endian, one real channel, no header |

Rules for the samples:

1. They are the numbers the source gave, at its own rate. No scaling, no DC removal, no filter, no resampling, no clipping, no removal of peaks.
2. A sample that was lost is **not in the file** and is never replaced. The file holds received samples only, back to back; `discontinuities` says
   where some are missing.
3. The file has exactly `2 × sample_count` bytes. An empty capture (no samples) is not valid.
4. No WAV. A WAV copy may be made for listening; it is not a capture.

## 2. Discontinuities, defined

Sample indices count from 0 in `capture.raw`. An entry

```json
{"sample_index": 4096, "missing_samples": 512, "reason": "overrun"}
```

means: between `raw[4095]` and `raw[4096]` the source produced 512 samples that are not here. `sample_index` is the **first sample after the
gap**.

- `1 ≤ sample_index ≤ sample_count − 1`. What came before the first or after the last sample is outside the capture, not a gap.
- Strictly increasing. Two losses at one place are one entry with the sum (reason `multiple` if the reasons differ).
- `missing_samples` is an integer of 1 or more, or `null`: something is missing and nobody knows how much. Never a guess.
- `reason`: `overrun` (the device had no room), `transport` (lost between device and computer), `source_restart` (the receiver was set up again;
  its timing starts over), `multiple`, `unknown`.
- `dropped_samples` is the sum of all `missing_samples`; `null` as soon as one of them is `null`. With no entries it is 0.
- The time of `raw[i]`, in sample periods from `raw[0]`: `i` plus the `missing_samples` of every entry with `sample_index ≤ i`. Undefined after a
  `null`.

**A reader must cut at every entry.** Phase rebuilt by summing is wrong across a gap of any size; `segments()` in [lrdcap.py](lrdcap.py) gives
the pieces.

## 3. Fields of `capture.json`

All are required. `null` means "not known" or "does not apply" and is allowed only where the table says so. A key not listed here is an error;
anything extra goes under `extensions`.

| Field | Type | Meaning |
|---|---|---|
| `schema_version` | `"lrd-capture-v1"` | |
| `capture_id` | string, `[A-Za-z0-9._-]`, 1–64 | unique in a collection |
| `device_type` | string | `"DM-32UV"`, `"synthetic"`, … |
| `device_revision` | string, null | the RF set-up the firmware reports (`"rf-A"`, `"rf-B"`) |
| `firmware_commit` | string, null | commit (7–40 hex) of the image that produced the samples; `null` when no firmware was involved |
| `sample_domain` | `"fm_discriminator"` | instantaneous frequency, real; not IQ, not audio after a speaker filter |
| `sample_rate_hz` | number > 0 | the native rate, nominal. 8000 for the DM32. A measured rate goes into `extensions.measured_sample_rate_hz` |
| `sample_format` | `"s16le"` | |
| `channel_count` | `1` | |
| `sample_count` | integer ≥ 1 | samples in the file |
| `center_frequency_hz` | integer, null | the frequency the receiver was tuned to |
| `capture_start_utc` | string, null | `YYYY-MM-DDThh:mm:ss[.fff]Z`, the computer's clock near `raw[0]`; not a precise time |
| `duration_seconds` | number | `sample_count / sample_rate_hz` (to 1 µs): the samples present, gaps **not** included |
| `dropped_samples` | integer ≥ 0, null | section 2 |
| `overrun_count` | integer ≥ 0, null | how many times the device had no room during the capture. One overrun can lose many samples |
| `discontinuities` | array | section 2 |
| `afc_state` | object | 3.1 |
| `channel_filter` | object | 3.1 |
| `gain_calibration` | object | 3.2 |
| `measurement_source` | `"synthetic"`, `"host_test"`, `"hardware"` | 3.3 |
| `raw_sha256` | 64 lower-case hex digits | of `capture.raw` |
| `extensions` | object, **optional** | free. Readers ignore what they do not know. Nothing needed to use the samples may be only here |

### 3.1 `afc_state` and `channel_filter`

`afc_state`: `state` is `"on"`, `"off"`, `"unknown"` or `"not_applicable"`; `register` is the raw register text (`"0x73=0x6681"`) or null;
`pull_range_hz` a number or null.

`channel_filter`: `state` is `"known"`, `"unknown"` or `"not_applicable"`; `register` as above (`"0x43=0x4048"`); `half_bandwidth_hz` and
`weak_signal_half_bandwidth_hz` a number or null.

`"on"`/`"off"` say what the register says. Whether the chip behaves so is a result, not metadata.

### 3.2 `gain_calibration`

| Key | Meaning |
|---|---|
| `status` | `"exact"` (made by a generator), `"measured"`, `"nominal"` (from a document or another radio), `"unknown"` |
| `hz_per_count` | number > 0, null when unknown |
| `uncertainty_percent` | number ≥ 0, null when unknown |
| `polarity` | `"positive_is_higher"`, `"positive_is_lower"` or `null` when not verified |

The samples are never scaled by it. For a DM32 without its own measurement: `nominal`, 0.171 Hz per count (5.7 to 6.0 counts per Hz, measured by
RadioFoundry on one radio, near 1 kHz), and `uncertainty_percent` 10.

### 3.3 `measurement_source`

- `synthetic`: computed. No radio and no radio firmware.
- `host_test`: the firmware's or host tool's code ran on a computer with samples that were made up.
- `hardware`: a physical receiver gave the samples. **Only this value supports a statement about a radio.** `firmware_commit` and
  `device_revision` should then be known; `null` there is valid but reported as a warning.

## 4. Reading a capture safely

Check, in this order: schema; file size; SHA-256; `duration_seconds`; order and range of `discontinuities`; their sum. `lrdcap.validate()` does
all of it and names each fault with a code (section 5). A capture that fails is rejected whole.

Two things the samples cannot tell on their own:

- **Clipping.** `±32767`/`−32768` in the file means the converter or the scale stopped there. A discriminator that saturates *before* the 3 kHz
  audio filter leaves no such mark.
- **Whether it is really zero-mean.** DC is the carrier offset plus the receiver's own offset.

## 5. Fault codes

`E_FILES` · `E_JSON` · `E_SCHEMA` (missing or unknown key, wrong type or value) · `E_SIZE` · `E_SHA` · `E_DURATION` · `E_GAP_RANGE` ·
`E_GAP_ORDER` · `E_GAP_SUM`. Warnings: `W_HARDWARE_UNKNOWN` (hardware capture without commit or revision), `W_OVERRUN_NO_GAP` (overruns counted
but no discontinuity).

## 6. Files here

| Path | What |
|---|---|
| `capture.schema.json` | JSON Schema, draft 2020-12. It cannot check size, hash, sums and order: use the validator too |
| `lrdcap.py` | reader, writer, validator, deterministic generator. Python 3.10+, standard library only |
| `examples/` | six valid captures, all `synthetic` |
| `fixtures.json` | sample count, size and SHA-256 of each example, and the fault code each negative example must give |

```bash
python3 lrdcap.py validate examples/*          # exit code 0 when all are good
python3 lrdcap.py examples OUTDIR              # writes the same examples again, byte for byte
python3 lrdcap.py negatives OUTDIR             # writes the broken ones named in fixtures.json
python3 lrdcap.py info examples/noise-clicks   # what is in it
```

The examples test readers. They are made-up numbers with integer arithmetic; **they are not a model of the DM32's noise**.
