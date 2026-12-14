<!-- SPDX-License-Identifier: MIT -->
# Baseline (Phase 15A, checkpoint 1)

## 1. The physically verified image, reproduced

The image on the operator's radio was built from commit `8636788` as `m17link-integration`. This phase rebuilt it from the pinned trees with that commit's time as the build identity, and got the **same bytes**:

| Item | Value |
|---|---|
| Profile | `m17link-integration` (B00) |
| SHA256 | `84ef3207a97a6583670416d0e46b5ded121b8da3b2ae3c43fecc68cdb081798f` (matches the installed image) |
| Build identity | `RFOUNDRY_GIT_TIME=1797270058 BUILD_SOURCE=fork BUILD_SOURCE_REPO=Shahar373/DM32-M17-Link` |
| RadioFoundry tree | PR 1593 at `56417e3ea1660122d5911e94bd4f761efbc46b74`, with the M17Link overlays |
| Compiler | csky-elf-gcc (GCC) 14.2.0; `-mcpu=ck803s -mlittle-endian -mno-high-registers -msoft-float -Os -ffunction-sections -fdata-sections`, LTO, `--gc-sections` |
| Command | `tools/memory/build_matrix.sh B00` (the make command is in `firmware/_work/memory/B00/meta.json`) |

The same profile built at this branch's base commit `5be7a85` embeds a different time and gives `405e56902799fd722dc49d06dcf55f1ff63ca1af3bb2fdcaf0b7c47d33d43ed8`, with identical sizes. This is the Phase 12.1 effect: the firmware embeds the commit time. All matrix rows therefore use the 8636788 time (the **measurement identity**), so they differ only by their switches. Candidates use their own commit's time (the **candidate identity**, [HANDOFF.md](HANDOFF.md) §3).

Overlays 0500, 0501 and 0502 (added in this phase) leave B00 bit-identical. This was checked after each one was added.

## 2. Memory regions (`boards/dm32/memory.ld`)

| Region | Origin | Length | Used (B00) | Free | % |
|---|---|---|---|---|---|
| FLASH (application) | 0x0300C000 | 901,120 (880 KB) | 751,804 | 149,316 | 83.43 |
| RAM | 0x00010000 | 211,456 (206.5 KB) | 184,200 | 27,256 | 87.11 |
| MODEM_BSS (modem SRAM) | 0x18004F90 | 12,128 | 6,144 | 5,984 | 50.66 |

Program flash outside the application: bootloader 0x03000000-0x0300BFFF and the codec slot 0x030E8000-0x030FFFFF (96 KB). Neither is touched by any build.

## 3. Sections (B00)

| Section | Region | Bytes | Notes |
|---|---|---|---|
| `.text` | FLASH | 556,788 | code |
| `.rodata` | FLASH | 183,464 | constants and strings; the linker merged away 34,125 B of duplicate strings |
| `.ramfunc` | RAM (loaded from FLASH) | 10,292 | code that must run from RAM (modem ISRs, flash routines) |
| `.data` | RAM (loaded from FLASH) | 1,260 | initialized writable data |
| `.vectors` | RAM | 512 | |
| `.ram_lo` | RAM | 16,556 | low RAM buffers (`RFOUNDRY_CPU_RAM`), including the 2,048 B IRQ stack |
| `.bss` | RAM | 122,424 | zero-initialized data, including the 34,100 B frame buffer |
| `.rtos_heap` | RAM | 33,152 | FreeRTOS heap_4 (`configTOTAL_HEAP_SIZE = 32*1024+384`): every task stack, queue and mutex |
| `.modem_bss` | MODEM_BSS | 6,144 | the 4 KB storage sector buffer and the 2 KB CPS buffer |

FLASH used = `.text + .rodata + .ramfunc + .data` = 751,804. RAM used = the end of `.rtos_heap` − 0x10000 = 184,200. Alignment fills: 1,686 B in flash and 522 B in RAM. The analyzer reconciles all of this with the map and `csky-elf-size` (accounting OK).

## 4. By subsystem (B00, bytes)

| Subsystem | FLASH | RAM | Largest RAM item |
|---|---|---|---|
| UI | 253,525 | 53,668 | frame buffer `fb_words` 34,100 |
| DMR | 69,218 | 16,442 | `txBursts` 2,726, `eng` 2,352, `dmrDataRxPacket` 2,160, air queue 2,048 |
| Networking | 61,508 | 14,024 | TCP `conns` 3,444, PPP `up` 1,896, HTTP `buf` 1,536 |
| Radio core | 45,351 | 7,376 | state machine `sm` 3,524 |
| M17 | 45,742 | 7,655 | `port` 5,200 |
| C runtime | 36,903 | 784 | |
| Diagnostics | 35,833 | 4,356 | DebugLink log ring 2,048 |
| Codec2 | 34,715 | 7,937 | `static_codec` 7,896 |
| Merged strings | 31,341 | 0 | |
| Hardware drivers | 30,239 | 11,316 | `.ramfunc` ISRs 8,140, fault stack 1,024 |
| Storage | 26,089 | 3,533 (+4,096 modem) | |
| HostLink | 18,828 | 2,250 (+2,048 modem) | UART RX 1,024 |
| Messenger | 15,047 | 7,035 | `app` 5,508 |
| Hebrew | 11,893 | 434 | |
| GPS | 10,871 | 653 | |
| RTOS | 9,298 | 35,852 | heap 33,152, IRQ stack 2,048 |
| Audio | 6,591 | 10,181 | AMBE vocoder state 7,168 |
| Analog FM | 3,756 | 136 | |
| Broadcast FM | 2,186 | 41 | |
| Band scope | 886 | 1 | (its UI code is counted under UI) |
| AM | 206 | 0 | |

Subsystem attribution is by object file and symbol name (`tools/memory/analyze_firmware.py`, `OBJ_RULES`/`SYM_RULES`). Features that live inside shared objects, such as analog FM inside the radio state machine, are attributed by symbol and are a lower bound. **The matrix deltas are the authoritative cost of each feature.** Top 100 lists: `docs/memory/data/top_ram_B00.csv`, `top_flash_B00.csv` and the dashboard.

## 5. Stacks and heap

The least static headroom is the `dmrrf` task, 76 B after the 128 B margin ([STACK_REPORT.md](STACK_REPORT.md)). The heap holds about 25.1 KB of task stacks, about 1.1 KB of TCBs, about 1.5 KB of queues and mutexes, and the 2 KB FM RX ring while FM receives. One physical reading showed 6,776 B free ([STRUCTURAL_OPTIMIZATIONS.md](STRUCTURAL_OPTIMIZATIONS.md) §9.6).
