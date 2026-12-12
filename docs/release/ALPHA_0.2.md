# M17Link Alpha 0.2 (hardware-validation candidate)

**For:** the operator's Baofeng DM-32UV (DM32.NRF.01.049, RF Revision A), a Windows x64 PC, the SDRplay RSP1B and
OnAir 4.3.0. **Status: NOT install-ready** (`install_ready: false` in `RELEASE_MANIFEST.json`; reasons below). It
replaces [ALPHA_0.1.md](ALPHA_0.1.md), whose install and recovery steps were wrong for this radio.

## What changed since Alpha 0.1

| Area | Change |
|---|---|
| Radio facts | Written for this radio: NRF 049 file `DM32_NRF_049_20251017.bin`, RF Rev. A, Puya data flash, one calibration page at 0x0B3000, backups in `C:\dm32\backup` ([dm32_identity.json](../hardware/dm32_identity.json)) |
| Install route | Boot-ROM route with `--slow-cable` and a full read-back, as DM32-Trunking validated on this radio. The Baofeng bootloader and `dm32_migrate.py` are no longer used ([OPERATOR_VALIDATION.md](OPERATOR_VALIDATION.md), [RECOVERY.md](../hardware/RECOVERY.md)) |
| Evidence | DM32-Trunking's results are reused as **historical** facts about the radio and kept apart from M17Link verification ([DM32_TRUNKING_KNOWLEDGE_TRANSFER.md](../hardware/DM32_TRUNKING_KNOWLEDGE_TRANSFER.md)) |
| Firmware safety | Overlay 0003: RX-only images refuse debug-link register, memory and pin writes and have no RAM-stub entry (ported from DM32-Trunking's no-RF patch) |
| Preflight | `m17link_preflight.py`: offline GO/NO-GO over the release, the image, the backups, the calibration page, the stock file, the merged file and the read-back. It never opens the radio unless the separately approved read-only ID stage is asked for, and then only `ping`, `version`, `diag` |
| Windows | The package now carries `libcodec2.dll` (LGPL-2.1, with source and notice), a self-test, the OnAir package checker and the synthetic recordings; CI unpacks and runs it on a Windows runner |
| SDR | Two-stage IQ decimator: RSP1B and PLUTO rates (2–10 MS/s) keep a neighbour 25 kHz away and 40 dB stronger out ([SDR_DECODER.md](../protocol/SDR_DECODER.md)) |
| Build | Release built by CI from the pinned RadioFoundry commit; firmware job runs on every push |

## Contents of `M17Link-alpha-0.2.zip`

| Path | What | Labels |
|---|---|---|
| `windows/M17Link-<ver>-windows-x64.zip` | CLI, `m17link.dll`, `libcodec2.dll`, C and Python SDK, Studio, analyzer, replay adapter, `m17kiss`, self-test, synthetic SigMF recordings, `.bat` launchers | IMPLEMENTED, BUILD_VERIFIED, HOST_VERIFIED on a Windows CI runner (see `evidence/selftest_report.json`) |
| `onair/m17link-m17-<ver>.onairplugin` | OnAir plugin, ABI 1, minimum OnAir 4.3.0 | BUILD_VERIFIED; package layout checked; **not loaded in real OnAir** |
| `firmware/daily-rx-only-novoice/` | `rfoundry_dm32.bin`, `.map`, `flags`, `version`, `build-checks.txt` | IMPLEMENTED, BUILD_VERIFIED, SIMULATION_VERIFIED (RadioFoundry host tests); M17Link hardware gates open |
| `firmware/REVISIONS.lock` | RadioFoundry, PR 1593 and tool revisions (full SHAs) | |
| `tools/` | `m17link_preflight.py`, `preflight.bat`, `check_onairplugin.py`, `m17link_selftest.py` | HOST_VERIFIED |
| `evidence/` | Windows self-test report, firmware preflight, firmware build checks, conformance summary | CI and host results, not hardware measurements |
| `docs/` | This file, operator validation, Windows validation, readiness matrix, hardware compatibility, recovery, knowledge transfer, identity file, readiness kit, install guides, Codec 2 study, licences, third-party notices | |
| `RELEASE_MANIFEST.json`, `SHA256SUMS.txt` | Every file with its SHA-256 and labels; `install_ready: false` | |

**Firmware image:** `daily-rx-only-novoice`, RadioFoundry 56417e3e (PR 1593) + overlays 0001–0003, board `dm32`.
546,032 B (60.59 % of 901,120 B) flash, 164,800 B (77.94 % of 211,456 B) RAM, every task fits its stack.
Features on: FM and repeaters, DMR Tier II, airband AM RX, broadcast FM RX, GPS, scan and dual watch, CPS, KISS
host link (M17 RX to the PC), PPP, DMR IP gateway, TCP/IP, HTTP and Web Control, SNMP, TFTP and ID DB, mDNS,
Debug Link (register, memory and pin writes refused in this build), watchdog, RF safety. It cannot transmit: `tx()` is a 4-byte stub.

**What is not in the release:** c2fx (on-radio M17 voice; its MIT grant is unanswered), the DMR codec slot (merged
on the operator's PC from their own NRF 049 file), backups, calibration data, the stock file, anything from
DM32-Trunking.

## Why it is not install-ready

1. No M17Link image has run on the DM-32UV. Gates HW2–HW9 are open ([READINESS_MATRIX.md](READINESS_MATRIX.md)).
2. The firmware on the radio now is not confirmed. HW0 confirms it, read-only.
3. The DMR codec slot is merged on the operator's PC; the merged file is checked by the preflight before any write.
4. The OnAir plugin has not been loaded in a real OnAir installation (HW8).
5. On-radio M17 voice stays out until the c2fx licence is settled
   ([CODEC2_FIRMWARE_STUDY.md](../development/CODEC2_FIRMWARE_STUDY.md)). The PC decodes M17 voice in this release
   (host-assisted voice+data mode).

## Download (GitHub Actions)

The release is built by the `release` job of the CI workflow on every push to the branch. GitHub keeps Actions
artifacts for 90 days; a signed-in GitHub account is needed to download them.

1. Open `https://github.com/Shahar373/DM32-M17-Link/actions/workflows/ci.yml?query=branch%3Aclaude%2Fstoic-goldberg-go1z0c`.
2. Open the newest run with a green tick.
3. Under **Artifacts**, download **M17Link-alpha-0.2**. GitHub gives a zip that holds `M17Link-alpha-0.2.zip`,
   its `.sha256` and `release_preflight.json`.
4. Unzip to `C:\m17link\`, then check the inner zip in PowerShell:

```bash
Get-FileHash C:\m17link\M17Link-alpha-0.2.zip -Algorithm SHA256
```

   The hash must equal the one in `M17Link-alpha-0.2.zip.sha256`.

5. Unzip `M17Link-alpha-0.2.zip` to `C:\m17link\` and check the release offline:

```bash
py C:\m17link\M17Link-alpha-0.2\tools\m17link_preflight.py --release C:\m17link\M17Link-alpha-0.2 --release-only
```

   Expected last line: `RESULT: GO (release files only; hardware side not checked)`.

With the GitHub CLI the same artifact downloads with:

```bash
gh run download --repo Shahar373/DM32-M17-Link --name M17Link-alpha-0.2 --dir C:\m17link
```

Then continue with [WINDOWS_VALIDATION.md](WINDOWS_VALIDATION.md) (gate G0) and [OPERATOR_VALIDATION.md](OPERATOR_VALIDATION.md).

## Building it yourself

```bash
firmware/scripts/fetch_radiofoundry.sh && firmware/scripts/build_profiles.sh daily-rx-only-novoice
```

```bash
WIN_DIR=build/packages FW_DIR=firmware/_work/pr/build/m17link-daily-rx-only-novoice tools/scripts/package_release.sh
```

The firmware needs the ARM toolchain and RadioFoundry's third-party tree (see
[BUILD_GUIDE.md](../development/BUILD_GUIDE.md)); the Windows package needs MinGW-w64 (see
[WINDOWS.md](../install/WINDOWS.md)).
