<!-- SPDX-License-Identifier: MIT -->
# Signal chain of the DM-32UV

What the firmware can put on air and what it gets back. Paths are in the pinned RadioFoundry tree (`firmware/_work/pr`, commit 56417e3e, with this project's overlays).
**Upstream bench** means measured on a radio by RadioFoundry and quoted, not repeated here.

## Two chips and an analog wire

The SoC (HR_C7000: C-SKY CK803S, DMR baseband, codec) and the RF chip (FD6818, a relative of the BK4819) are joined by **audio, not IQ**. That wire decides everything below.

There are two RF set-ups in the field: A (FD6818, the classic radio) and B (factory firmware `DM32.NRFB.01.050`). They differ in register words, which matters twice below. Which one the owner's two radios have is not recorded.

## Receive

| # | Stage | Format | What it does to a slow signal | Source, class |
|---|---|---|---|---|
| 1 | Antenna, LNA, mixer, IF, ADC (FD6818) | analog | noise figure about 6 dB or better: P25 72/72 frames at -122 dBm | hardware-dm32.md, upstream bench |
| 2 | Digital channel filter (FD6818) | internal IQ | **the only noise filter ahead of the detector.** 0x43 bits 14:12: 1.7 to 4.5 kHz each side; bits 11:9 a second width "when the signal is weak" | field meaning: public FD6818 and BK4819 notes; words used: source |
| 3 | AGC | internal | none for FM (limited next) | |
| 4 | AFC (FD6818, 0x73) | internal | **may pull a held tone to the center.** See below | open |
| 5 | FM discriminator (FD6818) | internal | **IQ and amplitude end here.** Threshold effect; clicks | 0x47 type 1; type 7 (AM) also works on this radio |
| 6 | Audio filters | analog out | high-pass 300, low-pass 3k and de-emphasis are bypassed: 0x2B = 0x0700 | `fd6818.c:45`, source |
| 7 | AFOUT to the SoC's ADC | analog | gain error, offset, noise, perhaps a coupling capacitor | board; not documented |
| 8 | HR_C7000 FM receive path | internal | low-pass near 3 kHz; its band-pass is off (`FM_BANDWIDTH` = 0) | `hrc7000_air.c:130` `copy_on` |
| 9 | Copy to the receive RAM | 8 kHz, int16, 2 x 256 | half every 32.0 ms, copied by the CPU in the interrupt, no DMA | `take_half`, line 184 |
| 10 | Ring of 512 samples | int16 | 64 ms: the modem task must run within 32 ms | `hrc7000_air.h` |
| 11 | Soft modem | int8, 5 samples a symbol | see [MODEM_AUDIT.md](MODEM_AUDIT.md) | |

Stage 9 as measured upstream on one radio (m17.md 5.4): 5.7 to 6.0 counts per Hz; +0.8 dB at 10 Hz, +0.6 dB at 50 to 100 Hz, 0 at 1 kHz, -1.4 at 2.5, -4.1 at 3, -32.8 at 3.6 kHz;
no high-pass "down to about 6 Hz"; sample clock within 1 ppm of an SDR.

### Is pre-detection information reachable?

* **IQ or IF samples: no.** Nothing in the source or the notes gives the SoC any. A public FD6818 guide has a serial IQ output, but its register map is not this part's, it needs three wires and only two of the chip's GPIOs reach the SoC. Class: UNKNOWN, treat as absent.
* **The channel filter: yes, by register.** It can be narrowed to about ±1.7 kHz. RadioFoundry runs that setting for AM, so the word is known to work, but not with FM and not with its width measured.
* **A linear detector: perhaps.** Register 0x47 picks the detector. FM (1) and AM (7) are proven here. Chips of the class also have a product detector ("USB" or "baseband"). If it works, 8 kHz audio would be a real, linear copy of a 3 kHz slice with its mirror image folded on: 3 dB lost, no threshold. REQUIRES HARDWARE VALIDATION.
* **The phase: yes, by arithmetic.** Frequency samples added up are the phase, so `exp(j·phase)` is the IQ after a hard limiter. That is the key finding of this work: see [WAVEFORM_FEASIBILITY.md](WAVEFORM_FEASIBILITY.md).

### What destroys information

| Loss | Reversible? |
|---|---|
| amplitude (the limiter) | no; about 1 dB for a slow tone in noise |
| noise beyond the channel filter mixed in by the discriminator | only as far as the clicks reach us whole (each is one turn of phase) |
| clicks clipped at ±5.6 kHz (gain 1) | avoidable: half the gain. The model shows no loss even at gain 1 |
| energy above 3 kHz | no; irrelevant to a slow signal |
| gain differing over frequency (+0.8 dB at 10 Hz) | yes, by scaling. **Without it a slow receiver loses 5 to 20 dB** |
| anything that removes DC | in part, if it is linear and its corner is known |

### The open question that decides the slowest rate: DC

A high-pass at 1 Hz would change the 10 Hz reading by 0.04 dB, so "flat to 6 Hz" does not exclude one. In the model a 1 Hz corner ruins symbols of 13 ms and longer, and 0.3 Hz those of 20 ms and longer. It also turns a steady tuning error into a drift. Two suspects:

1. **The RF chip's AFC.** Bit 4 of 0x73 is "AFC off". The vendor's own recipe for digital modes sets it ("Close AFC"), and RadioFoundry sets it for digital on two other radios with these chips.
   On the DM-32UV nothing does: set-up A never writes 0x73, set-up B writes 0x6681, which reads as AFC on, ±550 Hz. M17 works anyway, so it is slow or idle, but 10 Hz is as slow as anyone looked.
2. **A capacitor** between AFOUT and the ADC. Not visible in any document we have.

## Transmit

| # | Stage | What it allows | Source, class |
|---|---|---|---|
| 1 | Symbols, 2 bits each, 144 per 30 ms half of the TX RAM | any sequence, forever; written by the interrupt | `fill_half`, line 225; `boundary`, line 290 |
| 2 | The chip's pulse filter | fixed root raised cosine near 0.2, fixed 4800.00 symbols/s (0 to -3 ppm) | upstream bench, m17.md 6.3 |
| 3 | Modulation gain (`RF_MOD_BIAS`) | outer deviation 100 Hz to 6 kHz, 25 to 27 Hz a step, set at key-up | `hrc7000_air_mod_bias`, line 77 |
| 4 | Two-point modulation: crystal oscillator and VCO | **DC coupled**: a held outer level droops under 0.2 % in 300 ms | upstream bench |
| 5 | Power amplifier | constant envelope | |

* **It is direct frequency modulation, not audio.** No Manchester coding, balanced code or audio subcarrier is needed to send slow data.
* **Slow symbols are repeated symbols.** 4800/N per second, phase continuous. N = 2 is in the driver already (`hrc7000_air_tx_fit`, line 50) and checked on air for NXDN; larger N needs only the fit rule and the framer to allow it.
* **Four tones: ±D and ±D/3**, equally spaced by 2D/3. More tones would need levels switched faster than the pulse (dithering), a gain register written mid-transmission, or the FM path. All unproven.
* **No amplitude, no phase keying, no custom pulse** on this path. The pulse rounds only the first and last tenth of a millisecond of a slow symbol; the model finds no measurable loss.
* **Occupied bandwidth** (99 %, SYNTHETIC): 0.7 kHz at D = 300 Hz and 80/s, against 9.6 to 10.5 kHz for M17 (upstream bench).
* **Lead:** the carrier is unmodulated for about 45 ms after key-up.

**The other path**, 8 kHz samples into the FM modulator (prompt FIFO), has sent Bell 202 tones that decoded off air. It is not flat (1200 Hz came 4 dB below 2200 Hz) and nobody has measured it under 300 Hz, so it is a second choice.

## Bandwidths, kept apart

| Term | Value | Class |
|---|---|---|
| Channel spacing | 12.5 kHz | setting |
| Occupied bandwidth | 9.6 to 10.5 kHz today; 0.7 kHz for the slow candidate | upstream bench; SYNTHETIC |
| Channel filter (pre-detection), pass band | ±3.75 kHz (A), ±3.0 kHz (B), ±1.7 kHz (narrowest) | source; width not measured |
| Its equivalent noise bandwidth | 7.5 to 9 kHz (A); 3.4 to 4.5 kHz (narrowest) | ESTIMATED; model: 9.1 and 4.1 kHz at an assumed skirt |
| Discriminator output, audio | about 6 Hz to 3 kHz | upstream bench |
| Matched filter of a slow tone | about the symbol rate | theory |

A narrow filter after the discriminator is **not** the same as a narrow filter before it: noise has already been turned into clicks. The one exception is a receiver that first undoes the discriminator, as above.
