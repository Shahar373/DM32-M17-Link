<!-- SPDX-License-Identifier: MIT -->
# The built package

S7, 2026-12-29. Source of the programs: `83e6afc93886c21ca086c97ae0d1b973089e3027`. Built and tested by [run 52593923925](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52593923925) on `validation/composite-c4-windows-prep`.

| | |
|---|---|
| File | `M17Link-FP31-C4-Windows-Prep.zip`, 64,961,482 bytes, 349 files |
| SHA-256 | `565e09158f0969d2d05cbe93e804fa4cd49a0a416be750b92a1c9b1f4c588c0a` |
| Artifact | [18176630733](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52593923925/artifacts/18176630733), until 2027-03-29; GitHub wraps it in one more ZIP |
| Studio's setup in it | `80d83421aaee517c81c2a35127e6c3c94b7ef1a78e51d1ce876928d59f2b6d49`, from the candidate's own run 52393888367 |

**Tested there (Windows Server 2022, in a folder with a Hebrew name):** 18 of 18: both checks of the package, wrong and swapped files, the search for the recovery file, the backup check, Studio's demonstration, the updater's demonstration with and without a pulled cable, and with program and data on two drives; both windows seen open. HOST and SIMULATION.
Downloaded again and compared by S7: digest right, no file differs from its list, none is a firmware image.

**An earlier build was thrown away:** run 52593042047 was green although the updater's demonstration opened with an error window (S7-C4-1). The job now asks for the window's own title.

**Not tested:** Windows 11, SmartScreen's warning (the programs are not signed), 125 % and 150 % scaling, the owner's PC.
