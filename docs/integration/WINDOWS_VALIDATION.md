<!-- SPDX-License-Identifier: MIT -->
# Windows validation kit (Phase 9)

Target: Windows 11, Python 3.12 x64 from python.org (`py -3.12`), CH340 cable on COM4.

The kit is made by `tools/scripts/make_phase9_kit.sh` from one commit of this branch. It contains host software only.
**No firmware image is in the kit**, because the images link c2fx, whose licence question is open. Every script in
it is read only: nothing flashes, nothing transmits, nothing writes a setting, nothing resets the radio.
`tests/tools/test_phase9_kit.py` checks the scripts for any such command.

## Contents

| Path | What |
|---|---|
| `windows\check_kit.bat` (`kit_check.py`) | Offline validation, no radio: Python 3.12 x64, pyserial, PySide6, numpy, every file against `SHA256SUMS.txt`, `MANIFEST.json`, the SDK against the simulated radio (GET_INFO, quick replies read, written and read back), Studio imports, the tools' request plans. Ends with `RESULT: PASS` or `FAIL` |
| `windows\A_identify.bat` | Part A: which firmware is installed |
| `windows\B_fef59f1_diagnostic.bat A\|B` | Part B: the Codec 2 A/B readings at `fef59f1` |
| `windows\C_candidate.bat` | Part C: the Phase 9 candidate's readings |
| `windows\collect_diagnostics.bat` | Zips `results\` and the kit check for sending back |
| `windows\run_studio.bat` | Studio from the kit (simulation until the operator picks the COM port) |
| `tools\diagnostics\` | `fw_identify.py`, `hw_collect.py`, `tnc_status.py`, `c1a_report.py`, `m17kiss.py`, `known_images.json` |
| `tools\rfoundry\rfoundry_debug.py` | RadioFoundry's debug client from the tree the candidate is built from (MIT, `LICENSE.RadioFoundry`). For part B use the `fef59f1` client instead |
| `tools\preflight\` | The offline GO / NO-GO preflight of Alpha 0.2 |
| `sdk\python\m17link\` | The SDK, with `libm17link.dll` (its C core, MinGW-w64 x86-64) beside it |
| `studio\m17link_studio\` | Studio, same commit as the SDK |
| `docs\` | This file, HARDWARE_READINESS.md, KNOWN_ISSUES.md, RECOVERY.md, READINESS_KIT.md, NEXT_HARDWARE_TEST.md |
| `MANIFEST.json` | Repository commit and time, RadioFoundry base, each overlay's SHA-256, toolchain, the expected image hashes per profile, the fef59f1 pair, the debug client's hash, the SDK version, the Windows package hash, dependencies, the rules |
| `SHA256SUMS.txt` | Every file in the kit |

The full Windows package (`M17Link-<ver>-windows-x64.zip`, CLI, OnAir plugin, Codec 2 DLL with its source) is built
from the same commit by `tools/scripts/package_windows.sh`; its hash is recorded in `MANIFEST.json`.

## Steps

1. Unzip `phase9-kit.zip` to `C:\dm32\m17link\phase9-kit`. Check the zip against `phase9-kit.zip.sha256`.
2. `py -3.12 -m pip install pyserial PySide6 numpy`
3. `windows\check_kit.bat`. Expected: nine lines `PASS`, `RESULT: PASS`. A `FAIL` names the file or package.
4. Optional: `windows\run_studio.bat`, then close Studio before step 5.
5. Part A: `windows\A_identify.bat COM4` (HARDWARE_READINESS.md). Send `results\` before anything else.
6. Parts B and C only after approval, as HARDWARE_READINESS.md says.
7. `windows\collect_diagnostics.bat` and send `phase9_results.zip`.

## Dependencies

| Package | Version | Used by |
|---|---|---|
| Python | 3.12 x64 | everything |
| pyserial | 3.5 or newer | the debug client, `tnc_status.py`, Studio's serial link |
| PySide6 | 6.5 or newer | Studio |
| numpy | any current | Studio's signal views |

## What was checked here

On Linux (no Windows machine is attached to this session): the kit builds, `kit_check.py --any-python` passes all
nine checks against the assembled kit, a changed file makes it fail, and `libm17link.dll` is a PE32+ x86-64 image
that imports only system DLLs (`package_windows.sh`). Running the kit on Windows 11 is the operator's step.
