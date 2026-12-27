<!-- SPDX-License-Identifier: MIT -->
# Hardware contract for LRD-S2

**Preliminary 1, 2026-12-27.** From source, upstream bench figures and images built here. No radio was touched. Machine-readable: [hardware_contract.json](hardware_contract.json).

## Use these as constraints

| | Value | Class |
|---|---|---|
| What the firmware receives | FM discriminator samples, real, 8 kHz, 16 bit. **No IQ, no IF** | source |
| Audio band of those samples | about 6 Hz to 3 kHz (−4 dB), −33 dB at 3.6 kHz | upstream bench |
| Scale | 5.7 to 6 counts per Hz: ±5.6 kHz is full scale, bare noise clips | upstream bench |
| Filter **before** the discriminator | 1.7, 2, 2.5, 3, 3.75, 4, 4.25 or 4.5 kHz each side; today 3.75 (set-up A) or 3.0 (B), and 1.7 for weak signals | source; true shape not measured |
| What the firmware can send | one of 4 frequencies per 1/4800 s: ±D and ±D/3, phase continuous | source |
| Slower symbols | repeat the symbol: 4800/N per second, any N | source; N = 2 on air upstream |
| D | 100 Hz to 6 kHz in 25 to 27 Hz steps, one value per transmission | upstream bench to 2.4 kHz |
| Holding one frequency, sending | droop under 0.2 % in 300 ms | upstream bench |
| Holding one frequency, receiving | fine to about 100 ms; longer depends on the RF chip's AFC | **unknown** |
| Frequency offset | plan for ±1 kHz untrimmed, ±200 Hz trimmed; drift 2 Hz in 5 min | assumption; one radio measured |
| Clock error | plan for 10 ppm | assumption; under 3 ppm measured |
| Flash and RAM free under the 85 % gate | `m17link-dedicated` 76.9 KB and 9.0 KB; `m17link-fp3-full` 1.8 KB and 2.4 KB | built here |

## The trap

**Do not give a slow mode the full 10·log(rate) gain.** The limiter and discriminator come before our filter. Below the FM threshold a slower matched filter *after* the discriminator gains
about half as many dB as the rate falls. Model the chain in order: channel filter, discriminator, 3 kHz audio, 8 kHz samples, then your receiver. Numbers follow in the next revision.

## Not for S2 to assume

IQ or coherent reception; more than 4 tones; changing D within a transmission; a sensitivity gain from the 1.7 kHz filter; a signal wider than the filter in use.
