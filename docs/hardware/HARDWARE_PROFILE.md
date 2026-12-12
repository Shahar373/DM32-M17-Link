# Hardware profile

Sources:
- RadioFoundry `docs/spec/hardware-dm32.md` (cited as `hw:<line>`), `boards/dm32/*`, PR 1593 bring-up records
- our own builds

**Nothing here was measured on our unit.** Values marked *upstream* are the RadioFoundry authors' measurements.

## Equipment
| Item | Role | Status |
|---|---|---|
| Baofeng DM-32UV, stock firmware DM32.NRF.01.049 (HR_C7000 + FD6818) | Target radio (only one unit) | HARDWARE_UNVERIFIED; the board revision must be confirmed on the bench |
| CH340 USB-UART programming cable | UART0 host link, bootloader | – |
| SDRplay RSP1B | RX monitor and captures (SoapySDRPlay3) | – |
| ADALM-PLUTO | Lab TX/RX (phase 11) | – |
| Windows x64 PC | Studio, CPS | – |
| Raspberry Pi 5 | Linux host, Studio/SDK | – |

## DM-32UV

**Processor and memory**

| Topic | Value |
|---|---|
| SoC | HR_C7000 with a C-SKY CK803S core at 168 MHz (APB 84 MHz). Built `-mcpu=ck803s -mno-high-registers -msoft-float`; only c2fx uses `-mdsp` (hw:29-56) |
| Program flash | 1 MB XIP at 0x03000000 |
| Bootloader | 0x03000000–0x0300BFFF, never written |
| App | 0x0300C000, 880 KB (901,120 B) |
| Codec slot | 0x030E8000, 96 KB |
| RAM | 288 KB SRAM. The app region is 211,456 B, and it is the binding limit. The codec window is 83,456 B, never linked |
| Data flash | 16 MB SPI NOR (GD25Q128 class). **Protected:** 0x1000–0xC9000 (factory calibration) and 0x710000–0x711000 (calibration copy). The driver refuses writes below 0x700000 |

**Interfaces**

| Topic | Value |
|---|---|
| Display | 240×320 ST7789-class panel on 8-bit i8080. Driven as a 4-bit, 16-colour frame buffer of the 220×310 safe area (34,100 B) |
| Keys | 5×4 matrix sharing LCD data lines; encoder; PTT active low |
| Host link | **UART0 at 115200 8N1 on the programming cable. No USB data.** The cable's serial line doubles as the PTT line: the `sharedptt` gate needs 50 ms quiet and a 20 ms hold (hw:555-593). Host software must keep DTR and RTS low and must not poll during calls (the SDK does both) |

**RF**

| Topic | Value |
|---|---|
| Chips | FD6818 transceiver (BK4819-like). Two revisions, detected by PLL lock; if neither locks, all TX is refused. The HR_C7000 modem handles 4FSK, M17 TX included |
| TX bands | 136–174 MHz and 400–480 MHz |
| TX power steps | 0.5 / 1 / 2.5 / 5 / 8 W |
| RX-only bands | 108–136 MHz airband AM and 65–108 MHz broadcast FM (RDA5807M) |
| Mic route | GPIO 0x2E must be 0 for digital TX (*upstream*: with it at 1, the M17 eye fell from 0.61 to 0.07) |

**Baofeng bootloader** (*not used by M17Link on the operator's radio*, see [RECOVERY.md](RECOVERY.md)): hold PTT + SK1 at power-on (green LED).
- 1 KB blocks, CRC16-XMODEM, ID `BFUV32-V2`.
- The loader erases the whole app area, codec slot included, so every install re-merges the codec.
- About 2.5 min per install (*upstream*).

## Multi-mode capability matrix (DM-32UV with RadioFoundry + PR 1593)

**Hardware:** what the radio can physically do. **Firmware:** what the code does. **Our status:** what we verified.

| Mode | RX | TX | Firmware | Our status |
|---|---|---|---|---|
| Analogue FM (12.5/25 kHz, CTCSS/DCS) | yes | yes (136–174, 400–480) | upstream, preserved | HOST_VERIFIED (upstream host tests), HARDWARE_UNVERIFIED |
| DMR Tier II (both timeslots, talkgroups, contacts) | yes | yes | upstream (HR_C7000 + AMBE+2 from the stock image, merged at install) | as above |
| M17 voice 3200 | yes | yes | PR 1593 (`CONFIG_M17_VOICE`, `STATIC_CODEC`) | BUILD_VERIFIED |
| M17 voice+data 1600 | classified, not played | – | upstream decodes the LSF type; the radio does not play 1600 audio or send it. Host side: ours (encode/decode, SIMULATION_VERIFIED) | SIMULATION_VERIFIED (host only) |
| M17 packet (SMS) | yes | yes | PR 1593 | BUILD_VERIFIED; upstream on-air: not verified |
| M17 host data (KISS) | yes | yes, only after local arming on the radio | ours, overlay 0002 (`CONFIG_M17LINK_KISS`, in `daily*`), Tools > M17 host link page | BUILD_VERIFIED (image links), HOST_VERIFIED (port + TNC in the firmware tree's host tests), SIMULATION_VERIFIED (uiSim), HARDWARE_UNVERIFIED |
| Airband AM 108–136 MHz | yes (upstream: the demodulator path is a hypothesis) | **never** | RX only; TX refused in core, board band table and board `tx()` | HARDWARE_UNVERIFIED |
| Broadcast FM 65–108 MHz | yes (RDA5807M) | **never** | RX only | HARDWARE_UNVERIFIED |

A regression in FM, DMR, airband RX or broadcast RX blocks a release ([REGRESSION.md](../development/REGRESSION.md)).
The operator's kit for the first bench session is [READINESS_KIT.md](READINESS_KIT.md). Overlay 0001 changes nothing unless
`CONFIG_M17LINK_RX_ONLY=y`. With it, only TX is blocked, and the RX paths are unchanged.

## Bench test H1 (operator, not done)

**Purpose:** a spectrum and deviation check of a TX-capable profile.

**Set-up:**
- Into a **dummy load** through an attenuator to the RSP1B (or a spectrum analyser).
- On the operator's own licensed frequency.
- At the lowest power (0.5 W).

**Record:**
- deviation (±2400/±800 Hz targets)
- occupied bandwidth
- ACP
- symbol rate 4800
- carrier on/off timing, and that TX stops at the watchdog and maximum duration

See [BUILD_GUIDE §5](../development/BUILD_GUIDE.md#5-hardware-gate).
