> **Superseded (Phase 16).** Phase 9 record. Current: [docs/phase16/BUILD_REPORT.md](../phase16/BUILD_REPORT.md).

<!-- SPDX-License-Identifier: MIT -->
# Firmware build matrix (Phase 9.2)

## Inputs

| Input | Value |
|---|---|
| RadioFoundry | PR 1593 head `56417e3ea1660122d5911e94bd4f761efbc46b74` (images say `56417e3e-dirty`: the overlays are applied) |
| c2fx | `d0b42dc98ce030b88d37a3b0f25862b6daa6e848` (1.0.0), RadioFoundry's submodule |
| FreeRTOS-Kernel | `3a22924e0a9ddbbc8b0758881c33b3422a5cc20d` |
| Compiler | csky-elf-gcc 14.2.0 (`firmware/scripts/fetch_toolchain.sh`, layer SHA-256 checked) |
| Overlays | 22, applied once in name order: 0001–0008, 0100–0104, 0200–0206, 0300, 0301. A stamp (`.m17link-overlays`, SHA-256 of the overlay set) makes a second run skip them and refuses a tree with another set |
| Script | `firmware/scripts/build_profiles.sh <profiles>` |

All 22 overlays apply in order to a fresh `56417e3e` worktree, and the result is byte-identical to the build tree.
0300 adds the host TX state (radio UI) and its simulator values; 0301 only adds a simulator build switch
(`M17L_MSG_LONG`) and changes no image.

## Profiles

| Profile | Purpose | State |
|---|---|---|
| `m17link-daily` | The daily candidate: RX+TX with runtime TX inhibit and every protection, KISS TNC, Codec 2 3200/1600, apps, Session 3's reviewed UI switches (home unchanged) | BUILD_VERIFIED |
| `m17link-integration` (new) | daily + every reviewed radio UI switch: home D, English default with Hebrew selectable (`CONFIG_LANG_HE`), keypad layout A at start-up (B selectable), combined inbox as an extra view, notifications, link quality screens, quick reply editor, placeholder splash; standard message store. A test candidate. **It does not replace daily** | BUILD_VERIFIED |
| `m17link-experimental` | Session 3's experimental UI (home C) on daily, Band scope on at power-on | BUILD_VERIFIED |
| `m17link-c1a` | daily + `CONFIG_TASK_CPU` (CPU accounting for the C1a breakdown) | BUILD_VERIFIED |
| `m17link-c1a-ramfft` | c1a + the MBE FFT in RAM. Diagnostic only, never daily | BUILD_VERIFIED |
| `m17link-msg-long` | daily + 160 B messages, 12 × 48 B quick replies. Experimental | BUILD_VERIFIED |
| `daily-rx-only` | The daily set, cannot key (TX stub checked in the binary) | BUILD_VERIFIED |

## Checks every build passes

- zero compiler warnings;
- RX+TX images: the TX guard is linked and there is no RAM-stub entry; the RX-only image: the TX stub is in the
  binary and the host register writes are refused;
- Codec 2 1600 decoder and encoder linked where the profile has it; the KISS TNC linked;
- `m17link-c1a-ramfft`: the MBE FFT runs from RAM (`.ramfunc`); no other profile has it;
- **new:** no simulator code in the image (`tests/host/sim` or `m17l_apps_sim` in the linker map refuses the build);
- the static stack check: every task fits (MEMORY_REPORT.md).

## Reproducibility

The matrix was built twice at `6347dc8`, once incrementally and once from a clean tree. Every image hash matched
between the two passes. The build stamps the image with the repository's HEAD commit time, so a hash names one exact
commit. A documentation commit changes the hashes only through that stamp.

### At `6347dc8` (the code state verified by the two passes)

| Profile | Flash (B) | RAM (B) | SHA-256 of `rfoundry_dm32.bin` |
|---|---:|---:|---|
| m17link-daily | 678,776 | 183,536 | `a9f5c78123308a1bc03f0bffd02e7da4c5f9b6dc6f1ad1799e45606617c9504c` |
| m17link-integration | 722,256 | 184,032 | `8e293dcd65d6d08800cd5312a6fba0b3d0fcc0ca2ebc45561fe6a4c69f33ecaa` |
| m17link-experimental | 721,784 | 184,032 | `2c1a676d87dca815f4542ab0532859289b524de69d973d964360a7e23d6309b0` |
| m17link-c1a | 682,232 | 184,032 | `09b798981b5abb7eaa457645f71fdfc067a1b56d6ea393a1698fa515da617a99` |
| m17link-c1a-ramfft | 682,228 | 185,192 | `1dc3301c907b3d6a59884bb87f33196a9fd9eb1788cc7ca040e173129396ba3e` |
| m17link-msg-long | 679,528 | 186,456 | `63c1a6e9511045d929f2bf7a21553bc00a172f5569dcd6babc3ab0c5bd4689ad` |
| daily-rx-only | 586,992 | 173,000 | `26cb4719fbcbb34dd95fd11fe1710f6c9e528d3bc1843387aba84d6e5cc77a07` |

### The Phase 9 candidate commit

Commit `b8aa29b3e1111f48e57539e3a8e9fde5a0066865` (`b8aa29b`), built from a clean RadioFoundry tree (`git checkout -- . && git clean -fdx`, all 22
overlays applied once), zero warnings, every check above OK. Sizes are identical to `6347dc8`: no firmware source
changed between them. `m17link-daily` was built a second time from a removed build directory and gave the same hash.
To reproduce: `git checkout --detach b8aa29b`, then `firmware/scripts/build_profiles.sh <profile>`.

| Profile | Flash (B) | RAM (B) | SHA-256 of `rfoundry_dm32.bin` |
|---|---:|---:|---|
| m17link-daily | 678,776 | 183,536 | `530d2d97c328ec3eb42c05cdba1c9353230a1adda37b7ec290beb01f11999cfe` |
| m17link-integration | 722,256 | 184,032 | `1724b7ddef465e0c5398edd45dd12ebca7c9dcafe26b8d3b19b1b5029608cb6b` |
| m17link-experimental | 721,784 | 184,032 | `9e13a4466118c34826415061343a2d7ae3e6a43c819c2432232cf1b7c91f9534` |
| m17link-c1a | 682,232 | 184,032 | `89f91d87831b7c5da8eacacb2392ab616f187a2bed7f9c339b35b41e4b2dc06b` |
| m17link-c1a-ramfft | 682,228 | 185,192 | `bf305cbd3c1f431a615825e08b8bb68a70d777db552ac5fe13be12d7d924cdb7` |
| m17link-msg-long | 679,528 | 186,456 | `8350539b818cfb348071031c7087df3449a3475bbf184ca35ca99c4426aa735a` |
| daily-rx-only | 586,992 | 173,000 | `36d6ed4df4df8d15378b10c178d94f64cf7acc88c115e8b523b657a71a4b4f42` |

These are local builds. They are listed in `tools/diagnostics/known_images.json` (role `phase9-candidate`), so
`fw_identify.py` and `C_candidate.bat` recognize them on the radio.

## Recovery compatibility

The images keep RadioFoundry's application base (0xC000) and layout, so the recovery routes in
[RECOVERY.md](../hardware/RECOVERY.md) are unchanged: the boot ROM's stub loader answers regardless of the
application area, the bootloader and the data flash are never written.

## Licensing

Every RX+TX profile and `daily-rx-only` link c2fx, whose Codec 2 tables' licence grant is unanswered. No image is
published, uploaded or put in the Windows kit. Only `daily-rx-only-novoice` links no c2fx.
