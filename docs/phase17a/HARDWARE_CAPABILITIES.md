# Phase 17A: DM-32UV hardware capabilities for cryptography

**No hardware was touched.** Every finding comes from this repository, the pinned RadioFoundry tree (`606f3fe3…`,
cited as RF) and the documents they cite. RF's DM-32UV page itself labels values "(measured)", "(datasheet)" (the
HR_C7000 user guide v2.7, 2016) or "(unverified)"; those labels are carried over.

Confidence scale: **CONFIRMED** (measured on a DM-32UV by RF or by the operator, or a build fact verified in this
session) · **SUPPORTED BY REPOSITORY** (this repo or RF source/spec, not re-measured) · **SUPPORTED BY
DOCUMENTATION** (a datasheet as quoted by RF) · **INFERRED** · **UNKNOWN** · **REQUIRES HARDWARE VALIDATION**.

## 1. Findings

| # | Item | Finding | Confidence | Source |
|---|---|---|---|---|
| H1 | SoC | Hongruan HR_C7000 (sold by Dahua as DH4570) | SUPPORTED BY REPOSITORY | RF `docs/spec/hardware-dm32.md` §1 |
| H2 | CPU core | C-SKY CK803S, 32-bit, little-endian, 16/32-bit mixed ISA. **Not ARM.** The STM32F4 statement in `docs/architecture/FUTURE_CAPABILITIES.md` §1 ("STM32F4 has no AES hardware") refers to other RadioFoundry radios and does not describe the DM-32UV | SUPPORTED BY REPOSITORY; ISA target CONFIRMED (code builds and runs for `-mcpu=ck803s`; operator ran Phase 11/12 images) | RF hw §1; `HARDWARE_PROFILE.md` |
| H3 | FPU / DSP | Built `-msoft-float`; `-mdsp` used only for c2fx. No FPU used | SUPPORTED BY REPOSITORY | `HARDWARE_PROFILE.md` |
| H4 | Clock | 168 MHz core / AHB (24 MHz × 28 / 2 / 2), APB 84 MHz | SUPPORTED BY REPOSITORY (UART divisors that work on the radio imply it) | RF hw §1.1 |
| H5 | Program flash | 1 MB SPI NOR (GD25Q80 class, JEDEC C8 40 14), execute-in-place through LCSFC with a cache controller; app region 901,120 B | CONFIRMED (JEDEC read by the operator; app region from the linker script) | `dm32_identity.json`; RF `boards/dm32/memory.ld` |
| H6 | SRAM | 288 KB main SRAM; app region 211,456 B; 32 KB modem-shared SRAM (12,128 B used for RF cold state) | SUPPORTED BY REPOSITORY | RF hw §2 |
| H7 | External storage | 16 MB SPI NOR (Puya, JEDEC 85 20 18 on the operator's unit). Writes refused below 0x700000 | CONFIRMED (JEDEC); write floor SUPPORTED BY REPOSITORY | `dm32_identity.json`; `EXTERNAL_FLASH.md` |
| H8 | **Hardware AES engine** | **None documented.** RF's peripheral map lists timers, WDT, GPIO, UART, I2C, SPI, PWM, ADC, DAC, LCD, USB, SDIO, PIC, cache. No crypto block | UNKNOWN (absence in documentation is not proof of absence); for planning: **assume none** | RF hw §3 |
| H9 | Modem "scrambler" | `SCRAMBLE_REG` 0x38C: "built-in simple voice scrambler keys … unused". A DMR voice scrambler, not a general cipher | SUPPORTED BY DOCUMENTATION | RF `modem-hrc7000.md` |
| H10 | ALPU-MP on I2C0 | An external "AES-128 copy-protection authenticator" chip. It authenticates the vendor firmware; it is not a general-purpose AES engine and holds a vendor secret | SUPPORTED BY DOCUMENTATION; usability for us: **not suitable** (INFERRED) | RF hw §14 (line 1670) |
| H11 | **Hardware RNG** | **None documented.** RF code has no hardware random source; DMR AES seeds its IV sequence from a CBC-MAC of flash UID, DMR ID and uptime (`dmrAesSeqSeed`) | UNKNOWN (assume none) | RF `core/dmr/dmrAes.c:285` |
| H12 | Entropy candidates | ADC noise, RSSI/noise registers of the FD6818, timer jitter vs the 32.768 kHz RTC crystal. None characterised | REQUIRES HARDWARE VALIDATION | INFERRED from RF hw §3.7, §8.4 |
| H13 | Unique ID | SoC has no readable ID register ("its eFuse is not mapped out"); RF uses the data flash's 128-bit SPI NOR unique ID | SUPPORTED BY REPOSITORY | RF `debuglink.md` §3.9 |
| H14 | eFuse | Reached only through SPI master 3 ("eFuse only"); contents and any security function undocumented | UNKNOWN | RF hw §3 |
| H15 | Readout protection | None documented for the external program flash or data flash. Both were read in full by the operator | CONFIRMED (readout performed) | `dm32_identity.json` "backups" |
| H16 | Secure boot / signed images | None. The Baofeng bootloader accepts any image (CRC16-XMODEM); the ROM offers a serial download window | SUPPORTED BY REPOSITORY | `HARDWARE_PROFILE.md`; RF hw §1.2 |
| H17 | Memory protection / privilege separation | Not used by RF (single supervisor-mode image, FreeRTOS). No MPU use documented | UNKNOWN / INFERRED: not available to us |  |
| H18 | Debug access | UART0 DebugLink (READ_MEM of all main SRAM and program flash, unauthenticated); JTAG pins PTA0-4 left as JTAG by the IO mux | SUPPORTED BY REPOSITORY; JTAG accessibility on the PCB UNKNOWN | RF `debuglink.md` §3.10; hw §5.1 |
| H19 | RTC | Internal RTC on I2C2 with 32.768 kHz crystal and coin-cell backup | SUPPORTED BY REPOSITORY; whether time is kept across battery removal REQUIRES HARDWARE VALIDATION | RF hw §1, §3.3 |
| H20 | GPS time | GPS on UART1; time from fixes available only with a fix | SUPPORTED BY REPOSITORY | RF hw §12 |
| H21 | Toolchain | csky-elf-gcc 14.2.0, image digest verified in this session; libraries compile unmodified for ck803s (BUILD-SIZE EVIDENCE) | CONFIRMED (build) | `upstream.lock`; `BENCHMARK_RESULTS.md` |
| H22 | AES speed on the CK803S | Not measured. No ck803s emulator was available; nothing ran on the radio | UNKNOWN; REQUIRES HARDWARE VALIDATION | – |
| H23 | Timing side channels | The XIP flash path has a cache (0xE000F000); table-based AES reading tables from flash may have data-dependent timing | INFERRED; REQUIRES HARDWARE VALIDATION if table-based AES is chosen | RF hw §1.3 |

## 2. What this means

1. **Software AES only.** All encryption would run on the CK803S in software. That is normal for this class of
   MCU and is not a blocker (BENCHMARK_RESULTS: 1.4-3.6 KB of code for the candidates).
2. **No trustworthy random source is known.** This is the most important hardware gap. CTR's nonce discipline
   must therefore rest on **persisted counters** (as RF's DMR AES already does), not on random nonces, unless a
   hardware entropy source is characterised.
3. **No secure key storage exists.** No secure element (the ALPU-MP is not one for us), no readout protection, no
   secure boot, an unauthenticated memory-read debug path on the cable, and an external flash chip that anyone with
   the radio can read. **A key stored on the radio is protected only by physical custody of the radio.**

## 3. Facts that remain unknown

- U1 Whether the HR_C7000 contains any undocumented crypto, TRNG or key-storage block (eFuse contents).
- U2 Any usable entropy source and its min-entropy (ADC LSBs, RSSI noise, clock jitter).
- U3 AES-256 cycles per byte and stack high-water on the CK803S for each candidate.
- U4 Whether the RTC keeps time across a full power removal and how far it drifts.
- U5 Whether JTAG is reachable on the PCB and whether the SoC can disable it.
- U6 Whether the DebugLink can be compiled out of a profile without losing operator recovery paths (it is part of
  the lean feature set today).
- U7 Settings-store write endurance budget for a persisted counter (RF uses a reservation scheme to limit writes).
- U8 Timing behaviour of table lookups through the XIP cache.

All of U1-U8 except U6 require a radio, a datasheet not in the repository, or both.
