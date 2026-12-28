<!-- SPDX-License-Identifier: MIT -->
# The laboratory image

A separate receive-only build of FP3.1's own firmware. It does one new thing: raw discriminator samples from the modem's memory to a computer, with every loss counted. **Compiled and host-tested; it has never run on a radio.**

```
FD6818 -> converter -> HR_C7000 receive memory -> interrupt -> ring, 159 blocks -> host link task -> cable -> lrdhost.py -> LRD-CAPTURE-V1
                                                  lrdcap.c      5.09 s             lrdlab.c, lrdwire.c
```

## Why this shape

| Considered | Verdict |
|---|---|
| **A profile of its own from FP3.1's tree, plus one small overlay behind a switch** | chosen: same drivers and receiver set-up as the product, nothing of it in a production image |
| A command in the normal image | rejected: changes production, and shares it with a transmitter |
| The bench command FP3.1's tree has (`AIR_RAW`, tap of the air interface) | rejected: can also transmit, 64 ms of ring, cannot give a gapless stream |
| The existing `CHIP_REG` command for registers | rejected: writes any register |
| New firmware from nothing | rejected: another receiver set-up than the one under study |

## Files

| | |
|---|---|
| `firmware-lab/src/lab/lrdcap.*` | the ring: numbers, times, losses. No register, no RTOS |
| `lrdlock.*` | the locks: PA select pins, the RF chip's state word, the data flash |
| `lrdwire.*` | the bytes of the command |
| `lrdmark.*` | the mark on the display and in the version answer |
| `lrdlab.*` | the command itself, the list of allowed requests, time-outs |
| `hooks.patch` | the lines in FP3.1's files, all behind `CONFIG_M17LINK_LRD_LAB` |
| `PROFILE`, `build_lab.sh`, `audit_image.py` | what is on and off, the build, the checks of the finished image |
| `lab-host/lrdhost.py` | capture tool; `lab-host/simradio.py`: the simulated radio, running the firmware's own code |

## It says what it is

Every screen has a red strip over its bottom rows, "LRD LAB - RX ONLY", drawn after everything else and with its two colors kept in the panel's palette (`lrdmark.c`; a host test draws it over a screen with too many colors). The version answer has the line `lab=lrd-rx-only`, and the capture tool works with no radio that lacks it.

## The command

Debug link request `0x6C`; first byte is the operation. Everything little-endian. The radio speaks only when asked.

| Op | | Answer |
|---|---|---|
| 0 INFO | | set-up A or B, frequency, ring, counts of every kind of loss, refusals of the three locks |
| 1 START | limit in halves, 0 = until stopped | ok, busy, or refused off a DMR channel |
| 2 READ | first block wanted, 1 to 8 | that many answers of 526 bytes. A block is kept until a later READ names a higher number |
| 3 STOP | | |
| 4 REGS | | a fixed list of 42 registers with their values. **No address comes from the host** |
| 5 AFC | on or off | bit 4 of 0x73 before and after. The tool sets it back; without a host the radio does after 30 s |
| 6 BAUD | one of five rates | takes effect after the answer; falls back after 3 s |

Of FP3.1's own commands only ping, version, diagnostics, log, view and chip information answer, and of the radio command only the VFO, its frequency and DMR mode. Every other request is refused, and tuning too while a capture runs.

**What it can change:** the VFO's frequency and mode, and the AFC bit, all in RAM, gone at power-off. Nothing is written to the data flash, so codeplug, settings and contacts stay as they are. Putting the image on a radio replaces the program, and needs FP3.1 put back afterwards.

## Build

Needs the fetched tree and tool chain (`firmware/scripts/fetch_radiofoundry.sh`, `fetch_toolchain.sh`). It builds only; it opens no port. 20 s; with the four production profiles built twice 90 s.

```bash
research/lrd/hardware/firmware-lab/build_lab.sh /tmp/lrd-lab check prod m17link-fp3-full m17link-dedicated m17link-engineering m17link-hd-ref
```

The build stops at a warning, at a production image that differs, or when the audit finds a transmit function. The image has a fixed time, so the same tree gives the same bytes. **It is not committed and not for release.**

## Use, once the owner has approved a radio

```bash
python3 research/lrd/hardware/lab-host/lrdhost.py capture noise-01 --port COM5 --hz 433475000 --mode quiet --owner-approved-hardware
```

Without the last switch no port is opened. Before the samples start, the tool reads the registers and refuses if anything of the transmitter looks on. It writes `capture.raw` and `capture.json`; registers, losses and counters are in `extensions.lrd_lab`.
