# Readiness matrix (Alpha 0.2)

> **Historical record.** The current feature list is [FEATURE_MATRIX](../field-preview-2.1/FEATURE_MATRIX.md).

Two separate lists. **A software gate passing never passes a hardware gate.** Host tests, simulations, emulation,
CI runs and builds are software evidence. A hardware gate passes only when the licensed operator has done the step on
the real equipment and recorded what was observed.

## Labels

| Label | Meaning |
|---|---|
| IMPLEMENTED | The code exists and is reviewed; nothing more is claimed |
| BUILD_VERIFIED | It builds for its target (firmware image, Windows PE, plugin package) and the build checks pass |
| HOST_VERIFIED | Its tests pass on a host computer (Linux, or a Windows CI runner where said) |
| SIMULATION_VERIFIED | It passes against simulated radios, signals or links (synthetic IQ, RadioFoundry host tests, uiSim, qemu) |
| HISTORICALLY_VERIFIED (other firmware) | Shown on **this** DM-32UV by DM32-Trunking with **other** RadioFoundry firmware. Useful facts about the radio; not evidence for M17Link ([DM32_TRUNKING_KNOWLEDGE_TRANSFER.md](../hardware/DM32_TRUNKING_KNOWLEDGE_TRANSFER.md)) |
| M17LINK_HARDWARE_VERIFIED | Observed by the operator on this radio running an M17Link image. **No item has this label yet** |
| BLOCKED | Cannot go on until something outside this project changes (named in the row) |

Gate status words: **PASS**, **OPEN**, **PARTIAL** (the rest is named), **BLOCKED**.

## Software gates

| ID | Gate | Status | Evidence |
|---|---|---|---|
| S1 | M17 conformance (official `m17-conformance` f11283b) | PASS: 969 pass, 0 fail | `tests/conformance/results/`, [SDR_DECODER.md](../protocol/SDR_DECODER.md) |
| S2 | Independent cross-check against SP5WWP's tools | PASS: stream and packet both ways, analyzer at baseband and IQ | [CROSSCHECK.md](../development/CROSSCHECK.md) |
| S3 | Firmware profiles build; at least 10 % flash and RAM free in the Daily images | PASS: daily 594,204 B (65.94 %) / 173,128 B (81.87 %); daily-rx-only-novoice 546,044 B (60.60 %) / 164,800 B (77.94 %) | [RESOURCE_REPORT.md](../../firmware/RESOURCE_REPORT.md) |
| S4 | Static stack check of every task | PASS: daily, daily-rx-only, daily-rx-only-novoice (least free: idle task 120 B, as upstream) | RESOURCE_REPORT.md |
| S5 | RX-only images cannot key: board `tx()` is the 4-byte stub, the host packet TX path is absent | PASS (checked in the binary by `build_profiles.sh` and by the preflight) | CI `firmware` job, `build-checks.txt` |
| S5b | RX-only images refuse host register, memory and pin writes over the debug link and have no RAM-stub entry (overlay 0003, `CONFIG_STUB_ENTRY=n`; ported from DM32-Trunking's no-RF patch) | PASS: `debuglinkChipRegRxOnlyTest` 12 checks; `stub_entry_request` absent from the image | [DM32_TRUNKING_KNOWLEDGE_TRANSFER.md](../hardware/DM32_TRUNKING_KNOWLEDGE_TRANSFER.md) |
| S6 | RadioFoundry host suite with overlays 0001 + 0002 + 0003 | PASS: `make -C tests/host run` rc 0 | [TEST_REPORT.md](../development/TEST_REPORT.md) |
| S7 | Host-link UART selection, conflicts and malformed input | PASS: `hostlinkModeTest` 419 checks, ASan/UBSan clean | [HOSTLINK_MODES.md](../architecture/HOSTLINK_MODES.md) |
| S8 | Networking regressions kept (PPP, DMR IP gateway, TCP, HTTP/Web Control, SNMP, TFTP, mDNS) | PASS | [NETWORK_SERVICES.md](../network/NETWORK_SERVICES.md) |
| S9 | Firmware UI on every display class | PASS: `run-ui`, uiSim 11,975 screens, 0 problems | [FIRMWARE_UI.md](../ui-ux/FIRMWARE_UI.md) |
| S10 | Host SDK, application layer, IP-over-M17 simulation, web status | PASS: `tests/sdk` | TEST_REPORT.md |
| S11 | Studio, analyzer, replay, KISS simulator (offscreen Qt, synthetic signals) | PASS: `tests/integration` | TEST_REPORT.md |
| S12 | Soak, fuzz, leaks, saturation, voice continuity (accelerated simulation) | PASS (simulation only) | `docs/development/evidence/soak_phase3.json` |
| S13 | Sanitizers and valgrind on the C core and tools | PASS for our code | TEST_REPORT.md |
| S14 | Windows x64 package **runs on Windows**: unpacked on a GitHub `windows-2022` runner; `m17link_selftest.py` checks the CLI, the DLL, the Codec 2 DLL beside the module, the SDK, decoding of the synthetic captures and Studio offscreen | The release's `evidence/selftest_report.json` holds the result of the CI run. HOST_VERIFIED on a CI runner only, not on the operator's PC (gate G0) | CI `windows-validation` |
| S15 | Raspberry Pi 5 class (aarch64 Linux) | PASS **under qemu emulation only** | TEST_REPORT.md |
| S16 | OnAir plugin: ABI against a stand-in host; package layout checked against OnAir 4.3.0's install rules (`check_onairplugin.py`) | PASS; not loaded in real OnAir | [ONAIR_INTEGRATION.md](../development/ONAIR_INTEGRATION.md) |
| S17 | Licences of everything in the release | PASS for the release contents (no c2fx, no stock bytes, no backups). On-radio voice (c2fx) stays **BLOCKED** on its MIT grant | [LICENSES.md](../LICENSES.md), [CODEC2_FIRMWARE_STUDY.md](../development/CODEC2_FIRMWARE_STUDY.md) |
| S18 | Offline preflight (`m17link_preflight.py`): a wrong image, wrong flags, two calibration pages, a changed backup, the generic stock file, an unapproved ID stage, a report inside the backup folder and a read-back mismatch each give NO-GO | PASS: `tests/tools` 17 tests; the release itself is checked with `--release-only` in CI | [WINDOWS_VALIDATION.md](WINDOWS_VALIDATION.md) |
| S19 | Reproducible release from CI (artifact `M17Link-alpha-0.2`, `install_ready: false`) | Built by the `release` job | [ALPHA_0.2.md](ALPHA_0.2.md) |

## Phase 5B: RX+TX profiles (software gates)

| ID | Gate | Status | Evidence |
|---|---|---|---|
| X1 | `m17link-daily` and `m17link-experimental` build for `dm32`; ≥ 10 % flash and RAM free | PASS: 594,432 B (65.97 %) / 173,256 B (81.93 %); 644,976 B (71.57 %) / 179,640 B (84.95 %); stack check: every task fits (audio 1,620 B free). BUILD_VERIFIED | [profiles.md](../../firmware/profiles.md), CI `firmware` job `build-checks-rxtx.txt` |
| X2 | TX guard: Remote TX off at power-up, granted only from the keypad, 10 min lapse, dropped by TX inhibit; host cannot clear TX inhibit; injected-input hold | PASS: `m17linkTxGuardTest` 36 checks. HOST_VERIFIED | [TX_AUTHORIZATION.md](../architecture/TX_AUTHORIZATION.md) |
| X3 | Every host TX path gated (injected PTT and keys, rigctl, USB-audio PTT, DMR IP Gateway, debug-link DMR data, M17 KISS arming) | IMPLEMENTED; UI paths SIMULATION_VERIFIED (`run-ui`); network paths reviewed, not exercised on a radio | TX_AUTHORIZATION.md |
| X4 | RX+TX image proofs in the binary (real `tx()`, guard linked, no RAM stub, KISS linked) | PASS in `build_profiles.sh` and `m17link_preflight.py --rxtx` (`tests/tools`, 26 tests) | CI `firmware` job |
| X5 | Overlay 0004 changes no other profile | PASS: `daily-rx-only-novoice` and `daily` byte-identical with and without it | profiles.md |
| X6 | Distribution | **BLOCKED** for the binaries: both link c2fx (table licence unresolved; paths in [CODEC2_LICENCE_PATHS.md](../development/CODEC2_LICENCE_PATHS.md)). Built locally by the operator; not in any release artifact | [LICENSES.md](../LICENSES.md) |
| X8 | Native Codec 2 1600 in m17link-experimental (overlay 0005): decode on RX, encode on local TX, codec choice in the M17 menu | IMPLEMENTED, BUILD_VERIFIED, HOST_VERIFIED (`m17VoiceC1600Test`, uiSim). Real-time on the DM32 unmeasured (C1, C6). Data half on local TX is zeros | [profiles.md](../../firmware/profiles.md) |
| X9 | 1600 decoder CPU optimisation (paired envelope DFT) and codec timing diagnostics | IMPLEMENTED, BUILD_VERIFIED, HOST_VERIFIED: ARM proxy −12.4 % average / −11.9 % peak per half; quality metrics unchanged; `test_c2x1600` check 9; `m17VoiceC1600Test`, `m17BenchC1600Test`. Radio estimate ≈ 25.7 ms average, ≈ 32.9 ms worst case per 40 ms (estimate, target 25–30 ms worst case not met by estimate). HARDWARE_UNVERIFIED | [CODEC2_NATIVE_RESEARCH.md §10](../development/CODEC2_NATIVE_RESEARCH.md) |
| X10 | Encoder pitch: tests with known pitch, CI gate | HOST_VERIFIED: c2x1600 as accurate as the reference encoder (clean gross 3.1 % vs 2.4 %, octave 0.3 % both). No tracker change. Not a listening test | `research/codec2/results/pitch.json` |
| X11 | Standalone voice+data (on-radio data source and sink) | DESIGN only; TX data half is zeros until a source is registered | [STANDALONE_VOICE_DATA.md](../architecture/STANDALONE_VOICE_DATA.md) |
| X7 | RX+TX on the radio (R0–R4, T1–T7, C1–C6) | not started; each step needs the operator's approval, T steps a dummy load in an isolated lab | [RXTX_OPERATOR_TEST_PLAN.md](RXTX_OPERATOR_TEST_PLAN.md) |

## Facts reused from DM32-Trunking (HISTORICALLY_VERIFIED, other firmware)

These describe the radio. They are reused so the operator does not repeat the work. None passes an M17Link gate.

| Fact | Reused in |
|---|---|
| NRF 049, RF Revision A, program flash `C8 40 14`, data flash `85 20 18` (Puya), CH340 on COM4, boot-ROM stub v7 | [dm32_identity.json](../hardware/dm32_identity.json), what HW0 expects |
| Two identical full backups (1 MB, 16 MB) with `SHA256SUMS.txt` in `C:\dm32\backup` | HW1 is verify-only |
| One factory calibration page at 0x0B3000 | preflight check; never written |
| Stock file `DM32_NRF_049_20251017.bin` (SHA-256 `aff6b4dc…52dd`) | codec-slot merge (HW2), recovery |
| Boot-ROM write and recovery route with `--slow-cable` | HW2, [RECOVERY.md](../hardware/RECOVERY.md) |
| A RadioFoundry RX-only image ran; FM RX and DMR RX worked | what HW5 expects, nothing more |

## Hardware gates

All **OPEN**. Each needs the ones before it. **[APPROVAL]** steps need the operator's written approval in the session
log first; no automation, CI job, preflight or AI agent does them. Procedure: [OPERATOR_VALIDATION.md](OPERATOR_VALIDATION.md).

| ID | Gate | Acceptance | Status |
|---|---|---|---|
| G0 | Windows package and offline preflight on the operator's PC | WINDOWS_VALIDATION.md steps 1–8 PASS; preflight GO | OPEN |
| HW0 | Which firmware is on the radio now (read only) | `rfoundry_debug.py version` (or the stock boot screen) recorded in `dm32_identity.json`; nothing written | OPEN |
| HW1 | Backups (verify only, not redone) | Preflight backup and calibration checks PASS | OPEN |
| HW2 | **[APPROVAL]** Install `daily-rx-only-novoice` | Merged file: preflight `--merged` GO; written over the boot-ROM route; read-back: preflight `--readback` GO | OPEN |
| HW3 | First boot | `version` shows `56417e3e`; Puya flash and factory calibration accepted; watchdog quiet | OPEN |
| HW4 | No emission | PTT on FM, DMR, M17, airband and broadcast channels refused; the SDR sees no carrier | OPEN |
| HW5 | Conventional RX on M17Link | FM (CTCSS/DCS), DMR Tier II, airband AM, broadcast FM, GPS | OPEN |
| HW6 | M17 RX to the host | The operator's own licensed M17 signal: frames reach the PC; voice decoded on the PC | OPEN |
| HW7 | Host-link modes on the real cable | KISS, PPP, CPS read, Debug Link, one after another, each back to idle | OPEN |
| HW8 | SDR and OnAir with a real capture | Own capture decodes in CLI, Studio, analyzer; the plugin loads in OnAir 4.3.0 (**first real OnAir run**) | OPEN |
| HW9 | Endurance | Several hours on receive, no watchdog reset, no crash record | OPEN |
| H1 | **[APPROVAL] TX, later and separate:** bench TX into a dummy load | Not part of Alpha 0.2 | OPEN |
| H2 | **[APPROVAL] TX:** host TX via KISS | Not part of Alpha 0.2 | OPEN |

Airband (108–136 MHz) and broadcast FM are receive-only in every profile and are never keyed, not even into a load.
