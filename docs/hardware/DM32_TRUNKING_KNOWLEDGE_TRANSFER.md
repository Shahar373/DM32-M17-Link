# DM32-Trunking → DM32-M17-Link knowledge transfer

What the DM32-Trunking project learned on **this same DM-32UV**, and what it means for M17Link.

| | |
|---|---|
| Source | [Shahar373/DM32-Trunking](https://github.com/Shahar373/DM32-Trunking) at commit `1d2c4734301b28ebf17802122175fc59b398f8a2` (read only, nothing changed or run) |
| Their firmware base | RadioFoundry `a8941a69a2bf0f6846bae4a0739b6e55ff9772f4` (main, 2026-12-02, "DM-32UV: power levels in watts, PA ramps (#1049)") |
| Our firmware base | RadioFoundry PR 1593 head `56417e3ea1660122d5911e94bd4f761efbc46b74` + overlays 0001–0003 |
| Reviewed | 2026-12-12 |

DM32-Trunking has no licence file. Nothing was copied from it: facts (addresses, sizes, hashes, procedures) are
cited, and the one fix we ported (§4, F-SAFE-1) was written fresh against our tree.

## 1. Evidence labels

| Label | Meaning |
|---|---|
| **HW-owner** | The owner ran it on this DM-32UV and reported the result. DM32-Trunking holds no raw logs: its research files hold owner-reported tables. |
| **HW-fw** | The radio's own firmware counters or `diag` output, read by the owner. |
| **Host/sim** | Host test, simulation, synthetic signal or emulated radio. |
| **Source** | Read in RadioFoundry source or docs at their pin. |
| **Plan** | A written procedure that was never run. |

All their hardware results come from RadioFoundry images built from `a8941a69` with their own overlays. **None of
them is an M17Link result.** In our readiness matrix they appear as *HISTORICALLY VERIFIED on this DM32 (other
firmware)*. That label never counts as *M17LINK HARDWARE VERIFIED*.

## 2. Revision comparison: a8941a69 (validated on this radio) → 56417e3e (ours)

`a8941a69` is an ancestor of `56417e3e`. The two are 289 commits apart. The hardware-relevant files changed in
34 files (+1,707 / −401 lines):

| Area | Change in that range | Risk for M17Link on this radio | Action |
|---|---|---|---|
| `boards/dm32/power_levels.h`, `radio_dm32.c` | 500 mW level from the radio's own rows (#1452, `81b2888c`); DMR PA/TX fixes (`28a08283`, `a5074299`, `95b8f64b`, `2af2c543`); set-up B DMR AF level (`5ee99d59`) | TX only. Set-up B is not this radio (`rf A`). Our RX-only `tx()` is a 4-byte stub | none for RX-only; re-check before any TX profile |
| `platform/hrc7000/uart.c`, `link_uart.c` | "Shared PTT: noise on the serial line no longer keys the radio" (#1525, `3af56784`) | **Fixes their `ue 7` observation** (PTT shares UART0 RX). Good for a KISS link on UART0 | keep; verify `ue` counter at gate HW3 |
| `platform/hrc7000/audio_pcm.c`, `dmr_glue` | speaker queue (`f1662f05`), mic gain (`ba13ede9`) | Audio path changed since their DMR audio result | DMR RX audio must be re-checked on M17Link (HW5) |
| over-temperature monitor (`fda56716`, 85/100 °C) | added | Our Daily build has `CONFIG_THERMAL=0` (upstream default for dm32). RX-only: no PA heat | note for any TX profile |
| `drivers/flash` `flash_spi0.c` | **unchanged** | Puya `852018` data flash was accepted at `a8941a69` (HW-fw `flash 852018`) | same first-boot stop rule: `flash 852018`, `cal factory` |
| `stub/stubtool.py` | +822 lines; **first-stage refusal still present** (`stubtool.py:1625`, STAGE_MAGIC `2c1101c0`) | Fires only when 0xC000 still holds the stock vendor word. A RadioFoundry image starts `80 c0 20 70`, so it does not fire over an installed RadioFoundry image | over stock: install through DM32-Trunking's `dm32-stubtool.py` front end (F-INST-2) |
| `tools/hrc7000_codec.py`, codec map `dm32-nrf-049.json` | still know the NRF-049 file SHA `aff6b4dc…` | codec merge route unchanged | reuse |
| `docs/spec/hardware-dm32.md` §16 trap 11 (Puya) | still present | doc only | — |
| `drivers/cal/baofeng/baofeng_cal.c` `interp()` | **unchanged: int32 overflow still there** (line 220 at 56417e3e) | TX power only | F-CAL-1 |
| `3d5940b7` (#929) "DM-32UV RX deaf after an air session" | in our tree (ancestor check passed) | fixes an RX-path stall on this model | — |

## 3. Findings

Columns: **Source** (file in DM32-Trunking at `1d2c4734`, unless marked RF = RadioFoundry), **Shown** (what was actually
demonstrated, with label), **Applies?** (to M17Link), **Port?** (should a fix or tool be ported), **Verify?** (more
verification needed).

### 3.1 Boot ROM, bootloader, install and recovery

| ID | Finding | Source | Shown | Applies? | Port? | Verify? |
|---|---|---|---|---|---|---|
| F-BOOT-1 | The boot ROM answers in a window of about 48 ms after power-on; `--slow-cable` repeats the answer every 30 ms so a CH340 meets it. The ROM loads the stub into RAM; program flash untouched | research/15; hardware/DEVICE_PROFILE.md | HW-owner: both backups and every install used it, on COM4 with a CH340 | **Yes.** This is our install and recovery route. It does not depend on the application, so a KISS host link on UART0 cannot block it | reuse their procedure, no new tool | no |
| F-BOOT-2 | Stock bootloader `BFUV32-V2` (PTT+SK1) erases the whole application area **including the codec slot**, one session per power-on, no read-back | DEVICE_PROFILE.md; research/16 | Source + owner observation | Yes | **Never use it** for M17Link (route B, fallback only) | no |
| F-BOOT-3 | 0x0000–0xBFFF (bootloader) is never written: upstream `check_write_range` allows 0xC000..0x100000 only | research/28 §1.2 | Host + whole-flash compares after HW installs (HW-owner) | Yes | — | no |
| F-INST-1 | Route A install: boot ROM + stub v7, sector CRC read-back, resumable, `--board dm32 --slow-cable --baud off`, never `--boot reset`, `--force` or `--attach`; power off with the knob after each write | research/16; hardware/install-kit/README.md; sysmgr-kit scripts | HW-owner: 107/107 sectors, whole 1 MB compare identical (research/18); later 131/131 with codec | **Yes** | reuse their kit (`Install-Dm32LabImage.ps1` pattern) with our image | M17Link image not installed yet (HW2) |
| F-INST-2 | Plain upstream `stubtool --write-app` over **stock** firmware stops before writing (first-stage refusal: vendor entry word = STAGE_MAGIC). Their `tools/dm32-stubtool.py` decides the check per board; exit 2 = nothing written, exit 3 = write interrupted | research/17; FIRST_HARDWARE_EXPERIMENT.md | HW-owner (refusal, then success through the front end) | Yes if the radio is back on stock; **no** if a RadioFoundry image is installed (first word `80 c0 20 70`) | reuse their front end, do not re-implement | operator must first confirm what is installed |
| F-INST-3 | `--keep-from` / `--keep-below` sector-window guard: every sector the write would change must lie in the window, or nothing is written. An image that grows across a 4 KB boundary changes the window (110 → 111 sectors) | research/28 §3.1; 29b; 29c §2 | HW-owner (Phase 9/10 installs) + host | Yes (codec slot at 0xE8000 must survive) | reuse: install with `--keep-below 0xE8000` | — |
| F-INST-4 | Interrupted write: radio off, run the same command again; it resumes | sysmgr-kit README; research/28 §4 | **emulator only** | Yes | — | not shown on hardware |
| F-INST-5 | Two failed boot-ROM attempts → stop and change cable (FTDI FT232R); upstream measured CH340 failures on other units | hardware/README.md; kit READMEs | precaution; not a failure on this radio | Yes | copy the stop rule into our doc | — |
| F-INST-6 | Windows pitfalls: approval file typed in Notepad was refused (joined lines, wrong encoding); PowerShell 5.1 `"$pm:"` parse error; `py` running a Python without pyserial | research/29a §3; 29c | HW-owner (tooling) | Yes for our .bat/.py tools | our preflight writes only JSON and reads typed confirmation from the console | — |
| F-REC-1 | Return to stock through route A from the backup: **never run on the radio**; rehearsed on the emulator only | ROADMAP 3.8; FEATURE_MATRIX | sim only | Yes: it is our recovery plan too | — | **yes**: the first real use is a risk; keep both backup copies offline |
| F-REC-2 | No tool writes the data flash; the firmware cannot write below 0x700000. Data-flash backups are a record, not a restore path | windows-kit/DATA_FLASH_RESTORE_LIMITS.md; BACKUP_RESTORE_GUIDE.md | Source + policy | Yes | — | — |
| F-REC-3 | Whole 1 MB program-flash CRC compare after every write (`--verify-progmem`) | kit READMEs | HW-owner, PASS after each install | Yes | reuse | — |

### 3.2 UART and host link

| ID | Finding | Source | Shown | Applies? | Port? | Verify? |
|---|---|---|---|---|---|---|
| F-UART-1 | `ue 7` UART errors attributed to PTT sharing UART0 RX | research/18 | HW-fw | **Yes**: our KISS link uses the same UART. RF `3af56784` (#1525) in our tree addresses it | — | read `ue` during HW3/HW4 |
| F-UART-2 | UART0 carries the boot-ROM route, the stub route and the debug link used by all their diagnostics | research/17, 18 | HW-owner | Yes: our host link mode selector shares it (docs/architecture/HOSTLINK_MODES.md) | — | — |
| F-SAFE-1 | Their RX-only lab images set `CONFIG_STUB_ENTRY=n` ("host code could drive any pin") and their no-RF patch 0001 refused SoC register and FD6818 **writes** from the debug link | firmware/configs/rx-only-lab.cfg; patches/rx-only-sysmgr/0001 (overlay commit `4aee72f3`) | Host (48 runs) + linked-image symbol check; installed on the radio | **Yes, and we had the gap**: our RX-only build allowed debug-link `CHIP_REG` writes to SoC registers (GPIO B holds the PA selects), to memory and pins, and to the FD6818, and linked the RAM-stub entry | **Ported** (fresh code): overlay `0003-rx-only-no-host-register-writes.patch` refuses every write form in RX-only builds; RX-only profiles set `CONFIG_STUB_ENTRY=n`; `build_profiles.sh` and the preflight check both | host test `debuglinkChipRegRxOnlyTest` 12 checks pass; on the radio at HW3 (a refused write answers `REFUSED`) |
| F-UART-3 | Debug-link replies are bounded at 1002 bytes | research/29i §7 | Host | Low (our views are small) | — | — |

### 3.3 Flash, calibration, RF revision

| ID | Finding | Source | Shown | Applies? | Port? | Verify? |
|---|---|---|---|---|---|---|
| F-FLASH-1 | Program flash `C8 40 14` (1 MB), data flash `85 20 18` (Puya, 16 MB) | DEVICE_PROFILE.md; FIRST_HARDWARE_EXPERIMENT.md | HW-owner (stub reads) | Yes | recorded in `docs/hardware/dm32_identity.json` | — |
| F-FLASH-2 | First RadioFoundry boot: `flash 852018`, `cal factory`, `uo 0` | research/18 | HW-fw at `a8941a69` | Yes; `flash_spi0.c` unchanged to `56417e3e` | — | same stop rule at M17Link first boot (HW3) |
| F-FLASH-3 | Program-flash map: bootloader 0x0000–0xBFFF, application 0xC000–0xE7FFF (901,120 B), codec slot 0xE8000–0xFFFFF (NRF-049 uses 95,748 B) | research/06, 19, 25, 28 | build + HW compares | Yes. Our released image is 546,044 B (60.6 %) | preflight checks the image ends below 0xE8000 | — |
| F-CAL-1 | Calibration: the first 4 KB page in 0x1000..0xC8FFF whose last byte is 2; header `00 40 00 47 FF FF FF FF`; on this radio exactly one, at **0x0B3000**; `cal_page.bin` extracted and in `SHA256SUMS.txt` | DEVICE_PROFILE.md §2.3; BACKUP_RESTORE_GUIDE.md §5; tools/verify-dm32-backup.py | HW-owner (offline verification of the backups) | Yes | the preflight re-checks the rule against the backup (independent code) | — |
| F-CAL-2 | **Upstream bug**: `baofeng_cal.c interp()` computes `(hi - lo) * rem` in int32; overflows when neighbouring PA points differ by more than 76 counts (UHF step 1.75 MHz) or 141 (VHF step 0.95 MHz) → wrong TX drive | research/10 §8.2 | found offline, reproduced bit for bit on 300 synthetic pages; **whether this radio's page triggers it is not recorded** | TX only. **Still present at 56417e3e** (`baofeng_cal.c:220`). RX-only images never call it for TX | **yes, before any TX profile**: a 64-bit intermediate. Not needed for Alpha 0.2 (RX-only) | run their `dm32-cal-decode.py` on `cal_page.bin` (offline) before TX work |
| F-RF-1 | RF section **Revision A** (`rf A` from RadioFoundry's start-up detection) | research/18; ROADMAP 3.3 | HW-fw | Yes: set-up A FD6818 tables | — | confirm `rf A` again at HW3 |
| F-RF-2 | Set-up B (NRFB-050) behaves differently: old builds leave its receiver dead | RF_REVISION_IDENTIFICATION.md | upstream doc | No (this radio is A) | — | — |
| F-RF-3 | RSSI = FD6818 reg 0x67 / 2 − 160, no DM-32UV correction, "reads high" | research/29e §6 | Source + relative HW readings | Yes: our UI and KISS status show RSSI | label RSSI as relative in our docs | — |

### 3.4 Audio, DMR codec slot, modem

| ID | Finding | Source | Shown | Applies? | Port? | Verify? |
|---|---|---|---|---|---|---|
| F-AUD-1 | NRF-049 stock codec merged into the slot works on this radio: 594 frames, 5 calls, 0 lost, clear audio; image `658c180f…` 131/131 sectors | research/23, 25; install-kit/BASELINE.md | HW-fw + HW-owner | Yes: our Daily keeps DMR voice the same way (codec-id `dm32-049`, code SHA `cd0820a1…`, tables SHA `10684c33…`) | reuse their merge route; the preflight checks a merged image (`--merged`) | DMR audio on M17Link (HW5) |
| F-AUD-2 | Codec stack cost on C-SKY: **2,120 B** (audio task free 5,820 → 3,700 B of 6,144 B) | research/19, 25 | HW-fw, one short run | Yes: limits any on-radio Codec 2 (see CODEC2_FIRMWARE_STUDY.md) | — | — |
| F-MOD-1 | The HR_C7000 receives in **AF mode**, which has **no frequency-offset compensation**; a ~3.9 kHz offset (≈8.3 ppm at 469 MHz) stopped DMR sync completely, centred it decoded cleanly | research/29h; 29j §2 | HW-fw (lab, ADALM-PLUTO generator); **whose oscillator was off is unproven** (generator favoured) | Partly. M17 in PR 1593 is decided in software (`core/air` soft modem), which removes the tap's DC offset and fits level and offset per sync (RF `docs/spec/air-interface.md` §5–6). So M17 tracks an offset that DMR cannot. **AF ADC clipping at large offsets (inferred ±1216 counts at gain 0x26) would still hurt M17** (M17 outer deviation ±2.4 kHz > DMR ±1.944 kHz) | no code to port; their RX-only AFC design (`docs/afc-architecture.md`: RAM-only RX offset, never via the TX-shared `ref_trim`) is the model if one is ever needed | **yes**: measure M17 RX against a counter-checked generator at HW4; never use `ref_trim` for RX AFC (it moves TX too) |
| F-MOD-2 | AF gain 0x26 (vs 0x4C on DB25-D/RT10), DAC C 1762 ("unknown analog control"), FD6818 reg 0x73 read 0x4682 — meanings open; their notes disagree on the 0x73 reference value | research/29h, 29j, 29l | HW register reads; meaning unverified | Possibly (DC bias on the discriminator) | no | only if M17 RX shows a level or offset problem |
| F-MOD-3 | USBD (data type 11) dropped by the HR_C7000 driver | research/29k | Source | No (DMR only) | — | — |
| F-MOD-4 | Three soft-combining defects in `core/dmr/fec/dmrSoftComb.c` (patch 0014, overlay `29fce304`): sums survive a retune (D1), a stage overwritten while summed (D2), tag wrap (D3) | research/29l §9 | host tests only; field `stale` 0 | DMR RX with scan/dual watch is kept in our Daily | candidate for upstream, not ported (DMR is not our scope; their patch is unlicensed) | — |

### 3.5 CPU, memory, runtime

| ID | Finding | Source | Shown | Applies? | Port? | Verify? |
|---|---|---|---|---|---|---|
| F-MEM-1 | RTOS heap is the binding limit for a new task: least free **4,960 B**, threshold 2,048 B | research/19, 25 | HW-fw (short runs) | Yes: our KISS host path adds no task (runs in the host task) | — | read heap least-free at HW3/HW4 |
| F-MEM-2 | Least free stack of any task 460 B; watchdog max gap 275–423 ms; no crash records; endurance 1 h / 8 h **not run** | research/18, 19, 29 | HW-fw | Yes as a baseline | — | M17Link endurance (HW7) |
| F-CPU-1 | CK803S 168 MHz, soft-float, **no CPU-load counter** (watchdog gap is the only proxy) | research/06 §6 | Source | Yes: limits any on-radio Codec 2 claim | — | — |
| F-CFG-1 | A builtin codeplug gives radio DMR ID 0; host fixtures hide it (`radioCoreTest` returns a fixed ID) | research/29d | HW-fw + host | Yes: an M17 callsign from a builtin codeplug can be empty | — | check the M17 callsign screen at HW3 |
| F-CFG-2 | A mode started on top of a conventional channel is torn down by zone scan, dual watch or a codeplug reload | research/29d | Source + host | Low: M17 in PR 1593 is a channel mode | — | — |

### 3.6 TX power and RF emission (for later TX work only)

| ID | Finding | Source | Shown | Applies? | Port? | Verify? |
|---|---|---|---|---|---|---|
| F-TX-1 | Every TX path on the dm32 board: `tx()` → `pa_select()`, DAC B writes, `fd6818_set_state(TX)`, `burst_switch`; "the HR_C7000 has no autonomous RF keying on the dm32" | research/09 | Source at `a8941a69` | Yes: our RX-only stub sits at the same entry; line numbers moved | — | — |
| F-TX-2 | External no-emission check (positive control, ≥40 dB pad): FULL run never documented; QUICK 4/4 PASS | hardware/RF_MONITOR_PLAN.md | HW-owner, documentation limited | Their plan is reusable for our RX-only gate (HW6) | reuse the plan | yes |
| F-TX-3 | Unknowns never measured: PA pins and DAC B before `io_init`; FD6818 radiating in RX states | research/09 | — | Yes | — | part of HW6 |

## 4. What was ported or reused

| Item | How | Where |
|---|---|---|
| RX-only: no host register, memory or pin writes; no RAM-stub entry | new overlay and profile switch (F-SAFE-1), host test, build check, preflight check | `firmware/overlays/0003-rx-only-no-host-register-writes.patch`, `firmware/scripts/build_profiles.sh`, `tools/preflight/m17link_preflight.py` |
| Backup and calibration rules, NRF-049 hashes, codec window | facts re-implemented in the preflight | `tools/preflight/m17link_preflight.py`, `docs/hardware/dm32_identity.json` |
| Route A install and restore, approval files, stop rules | referenced, not copied: the operator uses DM32-Trunking's kit | `docs/release/OPERATOR_VALIDATION.md`, `docs/hardware/RECOVERY.md` |
| First-boot stop rule (`flash 852018`, `cal factory`, `rf A`) | copied as a gate | OPERATOR_VALIDATION.md HW3 |
| `--keep-below 0xE8000` codec-slot guard | referenced | OPERATOR_VALIDATION.md HW2 |

Not ported: trunking code (patches 0002–0010, 0013), soft-combining fix (0014, DMR-only and unlicensed), freq-diag
(0012, DMR-only sampling), counters (0011).

## 5. Inconsistencies found in DM32-Trunking (reported, not fixed: their repository is not ours)

1. FD6818 0x73: research/29h says set-up A never writes it; 29j compares the read value with 0x6681, which 29h gives
   for set-up B. The radio is set-up A.
2. RSSI register 0x67 attributed to the HR_C7000 in `docs/diagnostic-protocol.md` and to the FD6818 in research/29e
   and 29i (the code reads the FD6818).
3. README says the RF section is unknown; ROADMAP 3.3 records `rf A`.
4. research/29c says physical flashing was NO-GO; research/29d records Phase 10.3 installed. **So the firmware now on
   the radio is not known from the repository.** M17Link assumes nothing: the operator confirms it read-only first.

## 6. Experiments not repeated

Backups (two reads), calibration extraction, boot-ROM access on COM4, RF revision, Puya acceptance, NRF-049 codec
merge and DMR audio, RX-only no-emission QUICK checks: all are conclusive for their firmware and are **not** repeated.
M17Link re-checks only what its own image could change (first boot, `flash`/`cal`/`rf` lines, UART errors, heap,
DMR and FM RX, M17 RX, no emission).
