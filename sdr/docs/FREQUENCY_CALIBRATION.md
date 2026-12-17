# Per-device frequency calibration

Code: [`../m17link_sdr/calibration.py`](../m17link_sdr/calibration.py). The operator procedure, in Hebrew, is in
[`../pi/README_HE.md`](../pi/README_HE.md) §4.

**Nothing here writes to a device.** Specifically, nothing writes the Pluto's `xo_correction`, its EEPROM, its
firmware environment, the gateway's configuration or any production file. A profile is a JSON file on the host. A
correction is used by setting it in a *session* configuration (`ppm` / `rx_freq_correction_hz`), which lasts until the
device is re-opened.

## What is measured

| Quantity | Meaning |
|---|---|
| hardware oscillator error | The SDR's fractional (ppm) error. It is common to its RX and TX LO and its sample clock. |
| `rx_error_hz` / `tx_error_hz` | Measured minus true frequency, per direction. Stored separately because a lab may measure only one. |
| residual carrier offset | One transmission's offset after correction. It is estimated by the receiver's AFC and sync fit per transmission (`offset_total_hz`). It is **not** a calibration. |

An error measured on an M17 signal (`m17-sync-residual`) is the **sum** of the transmitter's error and the
receiver's error. To isolate the receiver, use a reference of known frequency (a CW generator, `cw-tone-fft`, or a
calibrated transmitter).

## Sign convention

Both corrections are **added** to the LO setting:

* RX: rx_lo = f − lo_offset + rx_correction. A signal measured e Hz high means the LO is e Hz low, so
  rx_correction = +e.
* TX: tx_lo = f + tx_correction. A transmitter measured e Hz high gives tx_correction = −e.

With the right sign the error after correction is about 0. With the wrong sign it is about 2e.
`calibration-sign-check` tests this from two measurements, before and after a temporary correction.

## Tools (all `python -m m17link_sdr …`, receive-only, offline)

| Command | Does |
|---|---|
| `calibration-report REC` | Estimates the error from one recording. `--save-profile DIR` stores it. |
| `calibration-aggregate REC REC REC … --serial S [--save]` | Combines several recordings into a robust estimate: median, 1.4826·MAD scatter, outliers beyond max(3σ, 50 Hz) dropped. It saves only when at least 3 measurements remain and their spread is within `--max-spread-hz` (default 100). Exit code 1 means the set is inconsistent. |
| `calibration-show [--serial S]` | Lists profiles, or shows one together with the session settings it suggests (`applied: false`). |
| `calibration-sign-check --before E --after E2 --correction C` | Returns `SIGN_OK`, `SIGN_INVERTED` or `INCONCLUSIVE`. |

Profile directory: `--dir`, else `$M17LINK_CALIBRATION_DIR`, else `$XDG_CONFIG_HOME/m17link/calibration`
(`~/.config/m17link/calibration`). The directory is never inside the repository.

## Applying a correction once

`apply_profile()` returns the configuration values for a profile. It refuses (`DoubleCorrection`) in two cases:

* the same profile is already applied with a non-zero correction;
* a non-zero correction of unknown origin is present, unless `replace=True`.

The AFC never receives the profile's value: its prior stays 0, and it estimates only the residual.

## The +3600 Hz observation

The +3600 Hz TX correction was seen once, on one unit, in one lab configuration. It is a test value in
`test_calibration.py` and nothing else. It is **not** a default anywhere, and every unit must be measured.
