# Codec 2 on the DM-32UV: firmware study

**Decision for Alpha 0.2: no Codec 2 in the released firmware.** The radio receives M17 and forwards it over KISS;
the PC decodes the voice (host-assisted voice + data). Nothing here was implemented: this page records why, and what
it would take. All figures are measured ones, with their source; none was measured by this project on the radio.

## 1. What exists today

| Item | Fact | Source |
|---|---|---|
| c2fx | Fixed-point Codec 2 **3200 only**, "written from the published description", MIT. Pinned by RadioFoundry `56417e3e` at `d0b42dc98ce030b88d37a3b0f25862b6daa6e848` (1.0.0) | c2fx `README.md`, `LICENSE` |
| 1600 mode | **not implemented** in c2fx or anywhere in RadioFoundry. PR 1593 classifies voice+data (type 3) streams but plays only 3200 | c2fx README ("unsuffixed names mean the 3200 bit/s mode, for good"); VOICE_QUALITY.md |
| On-radio 3200 decode | in our `daily` and `daily-rx-only` profiles (c2fx linked) | firmware/profiles.md |
| Host decode | the reference `libcodec2` (LGPL-2.1, commit `c7d739e5`), loaded at run time by the PC tools; 3200 and 1600 | THIRD_PARTY_NOTICES.md |

## 2. Licence

| Component | Licence | Open point | Obligation if shipped in firmware |
|---|---|---|---|
| c2fx code | MIT | none | keep the MIT notice |
| c2fx quantizer tables (`src/tables/c2_3200_tab.c`) | values from Codec 2 (LGPL-2.1) | c2fx asked the Codec 2 authors for an MIT grant (drowe67/codec2 issue 81, 30 Nov 2026): **unanswered**. c2fx shipped on its maintainer's own assessment ("interoperability data") | if the values are LGPL-2.1, a firmware image that contains them is a combined work: the user must be able to relink it with a modified table object (LGPL §6), i.e. ship the image's object files or source and a way to relink |
| A 1600 decoder | would need Codec 2's 1600 quantizers (scalar LSP codebooks and the joint energy/pitch "ge" codebook), again LGPL-2.1 values | the grant above covers only c2fx's 3200 tables; 1600 tables would need their own answer | same as above, larger |
| Reference `libcodec2` in firmware | LGPL-2.1 code | none (licence is clear) | relinking obligation; and see §3: it is floating-point |

This is why the released image is `daily-rx-only-novoice`: it links no c2fx (the build checks the linker map), so the
open question does not touch the release. That stays so until the grant is answered or the operator decides otherwise
with legal advice.

## 3. CPU budget on the CK803S (168 MHz, no FPU, soft-float)

Measured by c2fx's authors on a DM-32UV, `-mdsp -O2` (c2fx `docs/integration.md`, table "Radio | Core | Build"):

| Operation | Average | Peak | Share of real time |
|---|---|---|---|
| Decode one 3200 frame (20 ms of audio) | 14.7 ms | 18.7 ms | 74 % average, **94 % peak** |
| Encode one 3200 frame | 5.7 ms | 6.0 ms | 29–30 % (TX only; never in RX-only) |
| One decode with interrupts masked | 11.4 ms | — | — |

Instruction counts per 20 ms frame (`-mdsp -O2`, c2fx 0.2.1): 1.18 M to decode, 0.52 M to encode; without `-mdsp`
2.40 M and 1.56 M, because each 32×32→64 multiply becomes a `__muldi3` call. The HI/LO unit is not saved on a
context switch, so all c2fx calls must stay in one task (the audio task), together with any other user of the unit
(the stock AMBE codec runs on that task too: DM32-Trunking research/20).

No CPU-load counter exists on this core (DM32-Trunking research/06 §6); the watchdog's longest idle gap is the only
system-wide proxy.

### 1600 on the same core (estimate, not a measurement)

A 1600 frame is 40 ms of audio decoded as four 10 ms synthesis steps from interpolated parameters; a 3200 frame is
20 ms in two such steps. Synthesis dominates c2fx's decode, so **1600 would cost about the same CPU per second of
audio as 3200**: roughly 74 % on average and up to 94 % in the worst 20 ms, plus the 1600-specific dequantisation and
interpolation. That leaves the audio task almost nothing for anything else while voice plays, and it shares the CPU
with the radio, DMR and host-link tasks. A 1600 decoder would have to be written, measured on the radio and shown to
meet its deadline before any claim.

### Frame deadline

An M17 stream frame arrives every 40 ms. With 3200 it carries two codec frames (decode budget ≤ 40 ms, peak use 37.4 ms
= 94 %); with 1600 one 40 ms codec frame plus 64 bits of data. The receive chain (demodulation, Viterbi, Golay, the
KISS tap) runs on other tasks in the same 40 ms.

## 4. Memory budget

| Item | Size | Source |
|---|---|---|
| c2fx in the linked `daily` image (flash) | 24,722 B | RESOURCE_REPORT.md (`third_party/c2fx` row) |
| `daily-rx-only` − `daily-rx-only-novoice` (everything on-radio voice adds: c2fx, its `-mdsp` objects, the playback path) | +38,312 B flash, +7,984 B RAM (584,344 − 546,032; 172,784 − 164,800, Phase 4 builds) | build_profiles.sh output, 2026-12-12 |
| c2fx object limits (1.x) | `c2fx_dec_t` 412 B, `c2fx_scratch_t` 4,504 B decoder-only (5,392 B with encoder) | c2fx README |
| c2fx stack | decode about 440 B, encode about 425 B (Cortex-M4 analysis; C-SKY not analysed) | c2fx `docs/integration.md` |
| Audio task headroom on this radio | 5,820 B free without the AMBE codec, 3,700 B with it (of 6,144 B) | DM32-Trunking research/19, 25 (HW-fw) |
| RTOS heap least free | 4,960 B (threshold 2,048 B) | DM32-Trunking research/19 (HW-fw) |
| Flash and RAM free in `daily-rx-only-novoice` | 355,088 B flash (39.4 %), 46,656 B RAM | Phase 4 build |

Memory is **not** the limit: the novoice image has room for c2fx several times over. CPU time on the audio task and
the licence are the limits.

## 5. Options

| Option | CPU on the radio | Licence | Effort | Status |
|---|---|---|---|---|
| **A. Host-assisted voice (current)**: the radio forwards M17 frames over KISS; the PC decodes 3200 and 1600 with `libcodec2` | none | clean (LGPL library on the PC, dynamically loaded, source shipped) | done | **released** |
| B. c2fx 3200 on the radio (`daily-rx-only`) | 74 % avg / 94 % peak while voice plays | tables' grant unanswered | done upstream | built, **not released** |
| C. Add 1600 to c2fx (upstream, fixed point) | ≈ B (estimate) | needs 1600 tables: a new grant question | large: new quantisers, interpolation, tests against the reference, measurement on the radio | not started; belongs upstream in c2fx |
| D. Reference `libcodec2` in firmware | far over budget: floating-point on a soft-float core (c2fx exists because of this) | LGPL relinking obligation | — | rejected |
| E. Decode only the data half of 1600 on the radio, voice on the PC | nil (data bits are not coded) | clean | small | **already the case**: voice+data streams reach the host whole |

## 6. Conclusion

- The host-assisted voice and data mode stays the supported way: it costs the radio nothing, its licence is clean, and
  it handles 1600.
- On-radio 3200 (option B) is technically shown upstream on this radio model but runs near the deadline and carries
  the open table grant. It stays out of the release.
- On-radio 1600 is not implemented and should not be until (1) the table licence is settled, (2) a decoder exists and
  matches the reference bit for bit, (3) it is measured on the radio with the peak inside 40 ms and the audio task's
  stack and the heap above their thresholds. None of that is claimed here.
