<!-- SPDX-License-Identifier: MIT -->
# M17Link RC2.1 — Field Preview 1 (experimental candidate)

Status: **HOST, SIMULATION and BUILD verified. Not verified on hardware.** Branch `integration/rc21-field-preview-1`,
not merged anywhere. The UI design is frozen at `b89cd82` (owner decision).

## Contents

| Source | What |
|---|---|
| `develop` at `f79cfa1` | Baseline: reliable messaging, DATA ONLY, device roles, GET_DEVICE and identity, Gateway interoperability |
| PR #67 at `d821667` | RC2.1 handheld experience, overlays 1690 and 1691, UI stack headroom restored |
| PR #42 at `ebab788` | Boot experience: Phase 11 logo (`CONFIG_M17LINK_BOOT=0`) and start-up melody D, overlay 1675 |

Not included: PR #57 (persistent settings), PR #68 (telemetry), PR #33 and PR #66 (coherent SDR, host telemetry).
The only conflict was `docs/INDEX.md`.

Profile: `m17link-preview-rc21`. On this branch it inherits the boot change through `m17link-preview-next` →
`m17link-preview-reliable` → `m17link-preview-reliable-roles`. Build: `firmware/scripts/build_profiles.sh
m17link-preview-rc21`. The image is delivered outside the repository (no binaries in git): `M17Link-RC21-Field-Preview-1.bin`
with `SHA256SUMS.txt` and `PROVENANCE.txt`.

## Capabilities (effective build flags and linker map, not assumed)

| Capability | State | Evidence |
|---|---|---|
| M17 voice (Codec 2 3200 and 1600) and text | Present | `CONFIG_M17_VOICE=1`, `CONFIG_M17LINK_C2_1600=1`; build check "Codec 2 1600 decoder and encoder linked" |
| Reliable messaging (receipts, bounded retries) | Present | `M17L_RELIABLE=1`; `tests/datavoice/test_firmware_contract.py` |
| DATA ONLY receiver | Present | `M17L_DATAONLY=1` |
| GPS and Location v1 | Present; **location sharing off at every power-up** | `CONFIG_GPS=1`, `CONFIG_POSITION=1`, `CONFIG_M17LINK_POSREP=1`; `share_location` zeroed in `m17l_msgr_init`, never stored |
| KISS and host link | Present | `CONFIG_M17LINK_KISS=1`, `CONFIG_HOSTLINK=1`; build check "M17 KISS TNC linked" |
| RX_STREAM / TX_STREAM | Present; TX_STREAM only while the host is armed | `M17L_CAP_RX_STREAM`, `M17L_CAP_TX_STREAM` in `m17_tnc.c`; TX guard linked |
| GET_DEVICE (device status v1) | Present, read only | `M17L_OP_GET_DEVICE`, `M17L_CAP_DEVICE_STATUS` |
| Device roles (handheld, Gateway, PC) | Present | `CONFIG_M17LINK_ROLE=1`; `m17l_role_*` linked |
| Analog FM (RX, TX, tones) | Present | `CONFIG_FM=1`, `CONFIG_SUBTONE=1`, `CONFIG_FM_TX_TONES=1` |
| Broadcast FM | Present | `CONFIG_BCAST_FM=1`; `radio_bcast_capable` linked |
| Airband (AM) reception | Present | `CONFIG_AM_RX=1`; `radio_am_*` linked |
| DMR | Present; voice needs the codec slot merged at install | `CONFIG_DMR=1`, `CONFIG_MBE=1`; codec slot not linked |
| Boot logo and melody D | Present; melody once per power-up, silent at beep level 0, stopped by PTT | `CONFIG_M17LINK_BOOT=0`, `CONFIG_M17LINK_STARTUP_TONE=y`; `p_startup` linked |
| Audio Test (diagnostic) | Present, level 3, as in the RC2 profiles | `CONFIG_M17LINK_AUDIO_TEST=3` |
| APRS, DMR SMS and GPS, P25, NXDN, network services (PPP, HTTP, web control, SNMP, TFTP, mDNS) | Absent | Off in the profile (Lean base) |
| Persistent settings, telemetry codecs | Absent | `M17L_APPS_NO_PERSIST=1`; PR #57 and #68 not merged |

Every "Present" row is **unverified on hardware** for this candidate.

**Automatic transmission at start-up:** none. Location sharing is off. Host TX is disarmed until a host arms it.
APRS and DMR GPS are not built. The melody never keys the transmitter. Reliable messaging answers an addressed
message with a receipt (existing behavior). That reply is reactive, never sent at start-up.

## Build and validation (C-SKY, pinned `csky-elf-gcc` 14.2.0, RadioFoundry `56417e3e`)

| Item | Result |
|---|---|
| Two independent clean trees | Identical SHA-256 (in `SHA256SUMS.txt`) |
| Flash | 723,096 B of 901,120 B (80.24%); 178,024 B free below the codec slot |
| Static RAM (including the heap) | 178,544 B of 211,456 B (84.44%) |
| FreeRTOS heap (`ucHeap`, static) | 33,696 B |
| Compiler warnings | 0 |
| Stack gate | ok, every task at or above its floor (table below) |
| Preflight (release files) | Every firmware and profile check passes; misses only the network features Lean leaves out (`check_preview_preflight.py`) |
| Build checks | TX guard linked, no RAM-stub entry, Codec 2 1600, KISS TNC, no simulator code, no voice or settings prototype |
| Simulator | 21 `run-m17*` suites and `run-core` (melody), pytest 222, audio-lab profile test, ctest 25/25 |

| Task | Stack | Deepest | Free | Floor |
|---|---|---|---|---|
| start | 2560 | 1688 | 676 | 664 |
| host | 3008 | 1584 | 1228 | 1196 |
| input | 1024 | 432 | 396 | 364 |
| radio | 3104 | 2192 | 716 | 704 |
| ui | 2288 | 1452 | 640 | 608 |
| audio | 6144 | 4328 | 1620 | 1588 |
| dmr | 2048 | 1144 | 708 | 676 |
| dmrrf | 1344 | 712 | 436 | 404 |
| gps | 1536 | 352 | 988 | 956 |
| prvTimerTask | 1024 | 296 | 532 | 500 |
| prvIdleTask | 576 | 260 | 120 | 88 |
| start-up | 2048 | 308 | 1544 | 1512 |
| irq | 2048 | 424 | 1496 | 1464 |

## Binary format

Raw application image for the Baofeng DM-32UV (board `dm32`, C-SKY CK803S). It starts at `__app_start` 0x0300C000
(flash offset 0xC000; the entry point `Reset_Handler` is its first byte) and ends at 0x030BC898, below the codec slot
0x030E8000. It contains no bootloader (0x0000–0xBFFF) and no codec slot. The codec is merged at install from the
owner's own NRF-049 file, as in the documented procedure. It is not a stock-format update file: do not load it with the
vendor update mode.

Install and rollback: [INSTALL_ROLLBACK_HE.md](INSTALL_ROLLBACK_HE.md) (from
[docs/hardware/RECOVERY.md](../hardware/RECOVERY.md)). Physical acceptance: [ACCEPTANCE_HE.md](ACCEPTANCE_HE.md).

## Known limitations

- Nothing in this candidate was run on a radio. Every hardware behavior is unverified.
- Recovery route R1 was rehearsed on an emulated radio only (F-REC-1).
- The UI simulator `uiSimRC21` still draws the Preview 1 boot screen. The image draws the Phase 11 logo, as `uiSimNext`
  shows.
- DMR voice depends on the codec merged at install.
- Settings are not persistent (no new storage in Preview).
