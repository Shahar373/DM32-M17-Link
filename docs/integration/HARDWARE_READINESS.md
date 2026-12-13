<!-- SPDX-License-Identifier: MIT -->
# Hardware readiness (Phase 9)

**The integration candidate is not ready for installation.** It compiles cleanly in every profile and passes every
host, simulation and static check, but none of that is a hardware result. Each step below is the operator's, on the
operator's own radio, and each write is a separate **[APPROVAL]**. This phase flashed nothing and transmitted nothing.

Radio: DM-32UV, stock DM32.NRF.01.049 originally, RF Rev. A. PC: Windows 11, Python 3.12 x64, CH340 cable on COM4.

## Readiness by area

| Area | State | Evidence | Missing |
|---|---|---|---|
| Builds (all 7 profiles) | BUILD_VERIFIED | BUILD_MATRIX.md: zero warnings, TX/RX-only/codec/KISS/simulator checks, two identical builds | — |
| Stack (static) | BUILD_VERIFIED | MEMORY_REPORT.md: every task fits | Runtime high-water marks |
| TNC protocol, S2-B fix, quick reply sync | HOST_VERIFIED | API_COMPATIBILITY.md | A host session against the radio |
| Radio UI (D, Hebrew, keypad A/B, inbox, TX state, sizes) | SIMULATION_VERIFIED | uiSim, review package | Review on the radio's screen |
| Link quality halving | HOST_VERIFIED | `test_lq` | A long receive on the radio |
| Codec 2 1600 timing | BLOCKED | Physical runs exceeded 16 ms (peak 24.04 / 18.37 ms) | Part B |
| TX of any kind | not attempted | — | TX gates H1/H2 (docs/release/READINESS_MATRIX.md) |

## The order of hardware steps

### Part A: which firmware is on the radio now (read only, first)

Do not assume the radio carries the latest diagnostic build. Establish it first.

1. Close Studio and every program that uses COM4.
2. `windows\A_identify.bat COM4`.
3. Read the verdict:
   - **IDENTIFIED** names the profile and commit (from `tools/diagnostics/known_images.json`). Send the results folder.
   - **UNKNOWN**: the radio's image hash is not one this project recorded. Stop. Do not flash over it without the
     backups in `C:\dm32\backup` ([RECOVERY.md](../hardware/RECOVERY.md)).
   - **NO HASH** or failed requests: the radio did not answer RadioFoundry's debug link. It may run the stock
     firmware or DM32-Trunking. Stop and send the folder; nothing was written.

Part A sends only `version`, `support` (the radio hashes its own application image) and `view --section m17link`,
plus KISS GET_INFO/GET_STATUS. The hash takes about 20 requests while the radio keeps running.

### Part B: the Codec 2 A/B diagnostic at `fef59f1` (unchanged)

The isolated baseline is preserved: same commit, same images, same tools.

| Image | Profile at `fef59f1` | SHA-256 |
|---|---|---|
| A | `m17link-c1a` | `c03fd29a6761bf9e351bdc2fa01f7558cf1f3a1d9a439b5e80ea0d99294f976e` |
| B | `m17link-c1a-ramfft` (diagnostic only) | `2dc9f39742944781ca94d240e24b5296ea4ea5f1905eb07e47f0089bafe8f0b1` |

Build both at `fef59f1` exactly as [NEXT_HARDWARE_TEST.md](../development/NEXT_HARDWARE_TEST.md) section 1 says and
compare the hashes. Use the debug client from that same tree (`tools-fef59f1\rfoundry_debug.py`, SHA-256
`972eb34a…d860`). Installing each image is the operator's manual step with approval (section 2 there).

After installing image A: `windows\B_fef59f1_diagnostic.bat A COM4`. The script first identifies the image and
refuses to measure if the radio does not carry A. Then image B: `windows\B_fef59f1_diagnostic.bat B COM4`. Compare:
`py -3.12 tools\diagnostics\hw_collect.py compare <A collect> <B collect>`. Expected CRCs: 1600 `0xdf13a4ab`, 3200
`0xa64ba7a2`. Pass: the 1600 peak below 16 ms with margin to the 20 ms deadline.

### Part C: the Phase 9 integration candidate

Only after parts A and B are reported, and only with approval. The candidate's images are built from the commit and
with the hashes in [BUILD_MATRIX.md](BUILD_MATRIX.md) (local builds; not published).

| Use | Profile |
|---|---|
| First candidate on the radio | `m17link-daily` (unchanged look, standard messages) |
| UI review on the radio | `m17link-integration` (home D, English default, Hebrew selectable, keypad A) |
| CPU figures | `m17link-c1a` |

After installing: `windows\C_candidate.bat COM4`. It refuses to measure an image that is not a Phase 9 candidate.
Keep TX inhibit on and Remote TX off. No step of part C transmits.

## Recovery

[RECOVERY.md](../hardware/RECOVERY.md) (R1 back to stock from the operator's own backup; the boot ROM answers whatever
the application area holds). [READINESS_KIT.md](../hardware/READINESS_KIT.md) for the earlier kit's images.
