# Readiness matrix (Alpha 0.2)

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
| S3 | Firmware profiles build; at least 10 % flash and RAM free in the Daily images | PASS: daily 594,204 B (65.94 %) / 173,128 B (81.87 %); daily-rx-only-novoice 546,032 B (60.59 %) / 164,800 B (77.94 %) | [RESOURCE_REPORT.md](../../firmware/RESOURCE_REPORT.md) |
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
