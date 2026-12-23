<!-- SPDX-License-Identifier: MIT -->
# DM-32UV: what the radio hardware and firmware can and cannot do

Read from the pinned RadioFoundry source (`56417e3e`: drivers, `docs/spec/modem-hrc7000.md`, `docs/spec/m17.md`) and this repository. **Nothing was measured
here.** RadioFoundry's own bench results are quoted as "measured upstream", on a small number of radios.

| Class | Meaning |
|---|---|
| verified | in source code, or measured upstream |
| inferred | follows from verified facts |
| theoretical | possible on paper, no evidence either way |
| unknown | no source found |

## Summary

| Question | Answer | Class |
|---|---|---|
| Transmit faster than 4800 symbols/s? | **No.** The driver accepts 4800, or 2400 by sending each symbol twice | verified (driver); no rate register is known |
| Receive faster than about 6000 symbols/s? | **No.** Firmware sees audio sampled at 8 kHz that is 33 dB down at 3.6 kHz | verified response; limit simulated |
| Wider deviation? | Yes, up to about 6.7 kHz by register; measured linear to about 2.4 kHz | register verified; use above 2.4 kHz inferred |
| More than four levels? | No: the transmitter takes 2-bit symbols | verified |
| Other pulse shape? | No: fixed in the chip, root raised cosine near 0.2 (M17 uses 0.5) | measured upstream |
| 25 kHz receive filter? | Yes | verified |

## Chips

| Item | Finding | Class |
|---|---|---|
| Processor and modem | HR_C7000, C-SKY CK803S at 168 MHz, bus 84 MHz | verified |
| RF transceiver | FD6818, close to AT1846S; two RF sections | verified in the driver |
| HR_C7000 datasheet | not found | unknown |
| HR_C5000 (sibling) datasheet | data at 4.8 or 9.6 kbit/s, 12.5 kHz spacing only | inferred to hold for the C7000 |

## Transmit path

```
firmware dibits, 36 bytes per 30 ms -> chip's 4FSK modulator, fixed pulse, 4800/s -> two-point modulation of the FD6818
```

| Property | Value | Limit set by | Class |
|---|---|---|---|
| Symbol rate | 4800.00/s, 0 to −3 ppm | chip block | measured upstream |
| 2400/s | each symbol twice, pulse still the 4800 one | driver | verified |
| Levels | 2 or 4 | interface | verified |
| Deviation step | about 25 to 27 Hz | bias register, 1 to 255 | verified |
| Occupied bandwidth (99 %), M17 | 9.6 to 10.5 kHz | pulse and PLL | measured upstream |
| Adjacent channel, ±12.5 kHz | −28 to −34 dBc | same | measured upstream |
| Symbol errors by its own inter-symbol interference | about 1 in 1000 | pulse | measured upstream |
| Free waveform through the FM audio path (as AFSK uses) | 8 kHz samples | audio path | theoretical for 4FSK; bandwidth and DC response unknown |

## Receive path

```
FD6818 filter + discriminator -> analog audio -> C7000 ADC -> RX RAM, 8 kHz 16-bit, two halves of 256 samples -> interrupt every 32 ms -> soft modem
```

| Property | Value | Limit set by | Class |
|---|---|---|---|
| Sample rate at the firmware | 8 kHz | chip's audio path | verified |
| Response, relative to 1 kHz | 2 kHz −0.1 dB, 2.5 −1.4, 3 −4.1, 3.3 −12.4, 3.6 −32.8 | chip filter | measured upstream |
| Scale | 5.7 to 6.0 counts per Hz, so ±5.6 kHz fills 16 bits | chip gain | measured; clipping point inferred |
| IF filter settings | 12.5 kHz, 25 kHz, DMR | FD6818 register `0x43` | verified; **true shape unknown** |
| Hard and soft bits from the DMR demodulator | 4800/s only | chip | verified |
| DMA of samples to main memory | none: the processor copies | chip or driver | verified |
| Internal 32 kHz rate | exists, not readable | chip | unknown whether it can be reached |
| Processor's own ADC | not wired to the audio | board | verified |
| Soft modem load | 8.5 % of the processor | firmware | measured upstream; budgets 15 % average, 30 % peak |

## What this means for symbol rate

| Rate | Transmit | Receive | Simulated error floor without noise (4FSK) |
|---|---|---|---:|
| 2400 | only as doubled 4800 | yes | 0 |
| 4800 | **yes** | **yes** | 0 |
| 5400 / 6000 / 6400 | no | marginal: theoretical | 0 / 0.1–0.3 % / 1.8–2.5 % |
| 7200 | no | no (2-level only) | 10 % |
| 9600 | no | no | 22 % |
| 14400 to 24000 | no | no | over 30 % |

The receive limit is physical for this signal path. The transmit limit is in the chip block and driver; no register that changes it is known, and finding one would be reverse
engineering with an uncertain end. Even success on one side would not help: both must work.

## Bench evidence that already exists upstream

M17 voice, P25, NXDN 4800 and 9600 were received or transmitted by RadioFoundry on a DM32. P25 decoded 72 of 72 frames at −122 dBm. By the simulated threshold that
suggests a noise figure of about 6 dB or better; the 8 dB in [LINK_BUDGET_AND_RANGE](LINK_BUDGET_AND_RANGE.md) is on the safe side.

## Not known, to be measured before any new waveform

IF filter shape, deviation above 2.4 kHz, receive-to-transmit time, emission with two-level symbols, spread between radios.
