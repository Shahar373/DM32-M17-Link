<!-- SPDX-License-Identifier: MIT -->
# Getting the samples out

**Answer.** Continuous 8 kHz capture does not fit the cable's present 115200 baud. It fits from 230400 on, by calculation and simulation; **no rate above 115200 has been tried on a DM-32UV.** At 115200 the longest capture without a gap is 5.1 s with a silent cable, or 12.2 s read while it runs. That is enough for the first measurements ([MEASUREMENT_PLAN](MEASUREMENT_PLAN.md)).

## Why there is only one way out

| Path | |
|---|---|
| USB | none: the radio's body has no connector, the one on the battery only charges (hardware-dm32.md 3.11) |
| UART0 on the two-pin K1 jack, the programming cable | the only one |
| GPS UART, Bluetooth | internal modules, not brought out |
| Data flash as a buffer | would write the owner's flash: excluded |

## The sum

| | bytes/s | bit/s |
|---|---:|---:|
| Samples, 8000 x 2 | 16,000 | 128,000 |
| plus frame: number, time, flags, count, header, CRC: 534 bytes for each 512 | 16,688 | 133,500 |
| plus start and stop bit | | **166,900 on the wire** |
| 115200 carries (really 114,130) | 11,413 | 114,130 |

Turnaround comes on top: request, the radio's 5 ms poll, 2 ms of silence, the adapter's delay (up to 16 ms). The table takes 35 ms for each 8 blocks (0.256 s of signal).

| Rate | Radio's real rate | Blocks/s, needs 31.25 | Margin | Continuous | Without a gap |
|---:|---:|---:|---:|---|---|
| **115200** | -0.93 % | 19.5 | 0.63 | no | 5.1 s silent, 12.2 s read while running |
| 230400 | -0.93 % | 36.0 | 1.15 | on paper, thin | |
| **250000** | exact | 38.9 | 1.24 | on paper | up to 2097 s a capture |
| 375000 | exact | 53.7 | 1.72 | on paper | |
| 750000 | exact | 87.0 | 2.78 | on paper | |

460800 and 500000 are 3 % or more off on this clock and are not offered. `python3 lab-host/lrdhost.py plan` prints the table.

**250000 is the one to try first**: exact on the radio, and a rate that common USB adapters offer. Whether this cable and this radio carry it, only they can tell.

## Packing does not help

Lossless packing would have to reach 10 bits a sample at 115200. The model's noise needs 15 to 16 (prediction and Rice code, each block for itself), a weak carrier the same; only a strong carrier comes to 11 ([packing.json](results/packing.json), SYNTHETIC). Noise at nearly full scale has no redundancy. Dropping samples, bits or peaks is not an option: the slow signal lives in the area of those peaks.

## Three ways to capture

| Mode | How | For |
|---|---|---|
| **quiet** | start with a limit of up to 159 halves, nothing on the cable until it is over, then read | noise figures: activity on the host's line is known to reach the converter (hardware-dm32.md) |
| window | read while it fills, end before the ring overflows | the longest gapless record at 115200 |
| continuous | read as long as asked; refused at a rate that cannot carry it | from 230400 |

The ring is the 83,456 bytes the DMR voice codec would run in: 159 blocks, 5.09 s. The image never loads the codec.

## Rules of the cable

* **One direction at a time.** On this radio the host's line is also the PTT line. A radio that starts to send while the host still sends can latch its pin until the power is cut (upstream, seen on one radio; gotchas 16.5). So the radio only answers, the host sends nothing until the answer is complete or silent, and the radio waits 2 ms before it speaks. The simulated cable fails a test when both send at once.
* A new rate is confirmed by a good answer. Without one the radio goes back to 115200 after 3 s, and the tool too. Nothing is stored.
* 30 s without a host: the capture ends and the AFC bit goes back.

## Measured here (HOST and SIMULATION)

The firmware's own code runs behind a simulated cable. All of these give back every sample: 115200 quiet and window; 230400, 250000, 375000, 750000 for 12 s; a damaged bit, frame, tail or header in every 7th to 13th frame, or the first or last frame of every 3rd or 4th burst; reads of 1 and 37 bytes; writes of 1 and 3 bytes; adapter delays of 1 to 20 ms. The Python side handles 20 s of samples in about 0.1 s, so the computer is not the limit.

## Only a radio can tell

Whether the cable's level shifter and the radio's pin work above 115200; the adapter's real delay; noise from the cable; interrupt delays with the screen busy.
