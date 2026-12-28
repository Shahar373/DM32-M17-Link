<!-- SPDX-License-Identifier: MIT -->
# Laboratory installation and recovery package

For **one** DM-32UV: puts the receive-only laboratory image on it and brings it back. **Prepared, not approved. Nothing here has touched a radio;** installation is blocked inside the package until its gates are closed.

| | |
|---|---|
| Image | `m17link-lrd-lab`, 306,356 bytes, sha256 `0ecd0e2fb64ea988f5663341261ff9d05554305f6141c873a4030bf51ac08f95` |
| Radios | A or B of this project, with stock `DM32.NRF.01.049` and the FP3 image `b880de69…`. Everything else is refused |
| Package | `LRD-LAB-PACKAGE-2.zip`, 1,658,180 bytes, sha256 `6858dd6cbe449a229829e537de780b161b9c8608ca7883d723fb76be4b4435bf`. It replaces package 1 (`048d91f4…`), whose `first-boot` took a missing register for "transmitter off" (S7, LK-2) |
| Way back | the radio's own firmware from its own backup. FP3.1: closed, only its updater installs it |
| Computer | Windows 10 or 11, or Linux; Python 3.9 or later; no installation, no network |

| Read | |
|---|---|
| [OPERATOR_GUIDE_HE](docs/OPERATOR_GUIDE_HE.md) | step by step, Hebrew |
| [READINESS_HE](docs/READINESS_HE.md) | the six states, what blocks |
| [FAILURE_SCENARIOS](docs/FAILURE_SCENARIOS.md) | what can go wrong, and what was tried |
| [INTERNALS](docs/INTERNALS.md) | rules, recovery targets, how FP3.1 gets in |
| [LAB](manifests/LAB_MANIFEST.json), [RECOVERY](manifests/RECOVERY_MANIFEST.json), [BUILD](manifests/BUILD_MANIFEST.json) | manifests |

## Build it

The package holds firmware, so it is private and not in the repository. It comes out the same, byte for byte:

```bash
research/lrd/hardware/firmware-lab/build_lab.sh "$HOME/lrd-build" check
```
```bash
pip download pyserial==3.5 --no-deps -d "$HOME/lrd-build"
```
```bash
python3 research/lrd/hardware/lab-package/build_package.py --image "$HOME/lrd-build/tree/build/m17link-lrd-lab/rfoundry_dm32.bin" --flasher firmware/_work/rf --pyserial "$HOME/lrd-build/pyserial-3.5-py2.py3-none-any.whl" --out "$HOME/lrd-build/package"
```

## Test it

With `LRD_IMAGE`, `LRD_FLASHER` and `LRD_PYSERIAL` set to the same three; without them the tests are skipped. `LRD_PWSH`, a PowerShell 7, adds the launcher:

```bash
python3 -m pytest -q research/lrd/hardware/lab-package/tests
```

HOST and SIMULATION: the radio is the flasher's own `FakeRadio`. No firmware runs in it, so what the image does on a radio is not shown.
