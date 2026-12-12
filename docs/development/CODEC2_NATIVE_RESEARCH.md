# Native Codec 2 on the DM-32UV: Phase 5A research and Phase 5B integration

**Status: research. No firmware profile, release artifact or CI release input changed.** Alpha 0.2 still ships
`daily-rx-only-novoice` (no codec on the radio) and the host-assisted voice + data mode. Everything below was measured
on a PC, in a bare-metal C-SKY link that was never run, or under an ARM emulator. **Nothing was measured on the
radio, and no figure here shows that any implementation meets the DM32's real-time deadline.**

Tools and the 1600 prototype: [research/codec2/](../../research/codec2/README.md). Background and the Phase 4 budget:
[CODEC2_FIRMWARE_STUDY.md](CODEC2_FIRMWARE_STUDY.md).

The Alpha 0.2 package carries `CODEC2_FIRMWARE_STUDY.md` and `READINESS_MATRIX.md`, so both are left as released.
Changes for the next release:

- Correct the study's licence row: 1600 uses no "ge" codebook (section 3.1).
- Point the study at this page.
- Add this research as a matrix row ("S20, research, not in the release: host-verified prototype, on-radio timing not
  measured").

## 1. Result in one paragraph

The preferred path to standalone M17 voice + data on the radio is **c2fx's fixed-point kernels (MIT), with both
quantisers (3200 and 1600) written as formulas rather than copied tables, decoder first**. A working 1600 prototype on
those kernels (`c2x1600`, about 440 lines) decodes the reference encoder's 1600 bit-streams as intelligibly as the
reference decoder does (STOI 0.822 against 0.822), and its encoder's bits decode as well as the reference encoder's on
the reference decoder (0.823 against 0.822). On the CK803S it adds about 1.7 KB of flash and 100 B of decoder state
to c2fx, uses the same 4,504 B workspace and needs about 0.9 KB of stack. On the ARM proxy it costs the same
instructions per second of audio as c2fx's 3200 decoder. The reference Codec 2 is not a candidate on this radio: it
needs about 9.4 KB of heap per mode, a 14–17.5 KB stack (the audio task has 6,144 B), libm and double-precision soft
float. **Blockers before any of this ships:** the licence decision (section 3), a timing measurement on the radio,
c2fx's encoder pitch gap (TX only), and the hardware tests in section 8.

## 2. Candidates

| Candidate | What it is | Verdict |
|---|---|---|
| Reference Codec 2 (`c7d739e5`) | Floating point, LGPL-2.1, `malloc` at create | **Rejected for the radio** (section 5: stack, heap, libm, float). Stays the PC decoder and the reference for every comparison |
| c2fx 1.0.0 (`d0b42dc9`) | Fixed point, MIT, 3200 only, written from the published description; measured on a DM-32UV by its authors | **Basis.** Its 3200 tables are the open licence question |
| c2x1600 (this phase, prototype) | 1600 bit layout, absolute LSP grids, four-sub-frame interpolation, four-row encoder, lost-frame repeat; calls c2fx's analysis and synthesis unchanged | **Preferred 1600 path**, research only |
| Other embedded Codec 2 builds | Not surveyed beyond c2fx in this phase. Codec 2's own MCU target (the SM1000, an STM32F4) runs the floating-point code on a core with an FPU, which the CK803S lacks | Not a source for this radio |

## 3. Licence

### 3.1 What the two quantisers actually are

The open question since Phase 4 is c2fx's `src/tables/c2_3200_tab.c`, whose values come from Codec 2's LSP-difference
codebook files (`dlsp*.txt`, in an LGPL-2.1 repository, files with no header of their own). The MIT grant asked of
the Codec 2 authors (drowe67/codec2 issue 81) is still unanswered.

Reading the values shows that they are not an arbitrary trained table. Each of the ten 3200 quantisers is a uniform
grid of 32 levels in Hz:

| 3200 LSP | Levels (k = 0..31) |
|---|---|
| 1, 2, 3, 7, 8, 9, 10 | 25·(k+1) |
| 4, 5, 6 | 25·(k+1) for k ≤ 7, then 200 + 50·(k−7) |

The 1600 quantisers (Codec 2 `lsp1..10.txt`, absolute LSP values) are uniform grids too:

| 1600 LSP | First (Hz) | Step (Hz) | Bits |
|---|---|---|---|
| 1 | 225 | 25 | 4 |
| 2 | 325 | 25 | 4 |
| 3 | 500 | 50 | 4 |
| 4 | 700 | 100 | 4 |
| 5 | 950 | 100 | 4 |
| 6 | 1100 | 100 | 4 |
| 7 | 1500 | 100 | 4 |
| 8 | 2300 | 100 | 3 |
| 9 | 2500 | 100 | 3 |
| 10 | 2900 | 200 | 2 |

`test_c2x1600` checks the second table against the 1600 codebook files value for value. The pitch and energy
quantisers of both modes are formulas in Codec 2 itself (`encode_Wo`, `encode_energy`), not tables. **Correction to the
Phase 4 study:** 1600 does not use the joint energy/pitch ("ge") codebook (2400, 1400, 1300 and 1200 do).

### 3.2 Proposed compliance path

1. Write the quantisers of both modes as these parameters (first value, step, size, and the 3200 break at k = 7),
   with a reference to the M17 and Codec 2 bit-stream description, and **do not** copy the codebook files. c2x1600 does
   this for 1600. For 3200 it would replace `c2_3200_tab.c` with the two formulas above (a change best made upstream in
   c2fx).
2. The rest of c2fx and c2x1600 is MIT. c2x1600 copies no Codec 2 code. To match the reference, this phase read
   Codec 2's `codec2.c` for the 1600 bit layout and its decoding rules: LSP ordering and spacing, which sub-frames
   are interpolated and how, and the start-up values. It then wrote those rules anew on c2fx's kernels, and tested
   them only black-box (bit-streams in, audio out). Whether rules learned that way are free interoperability facts is
   a legal judgement, not an engineering one.
3. The operator decides with legal advice, and keeps the c2fx grant question open. Until then the release image
   carries no codec (unchanged).

This is an engineering assessment, **not legal advice**. If the formulas are still taken as covered by LGPL-2.1, the
obligation is LGPL §6 for the image: the user must be able to relink it. All M17Link firmware source is public, so
that is satisfiable, but it must then be documented with the image.

### 3.3 Obligations by option

| Option | Licence of what ships on the radio | Obligation |
|---|---|---|
| c2fx + formula quantisers (preferred) | MIT | keep the MIT notices (c2fx, M17Link) |
| c2fx as pinned today (`c2_3200_tab.c`) | MIT code + table values of unresolved status | as today: not in the release |
| Reference Codec 2 linked into the image | LGPL-2.1 | relinking (§6), source offer, notices. Technically rejected anyway |

## 4. Quality (host, objective)

Eight speech files: four synthetic voices shipped with c2fx (MIT) and four Codec 2 test recordings (`hts1a`, `hts2a`,
`kristoff`, `ve9qrp_10s`, used from the fetched checkout, not committed). Every chain is compared with the input
speech: STOI (0–1, higher is better) and log-mel spectral distance (dB, lower is better). The results are in
`research/codec2/results/quality.json`.

| Mode | Chain (encoder → decoder) | STOI mean (min) | Mel distance to input |
|---|---|---|---|
| 3200 | ref → ref (baseline) | 0.864 (0.786) | 6.16 dB |
| 3200 | ref → c2fx | 0.864 | 6.31 dB |
| 3200 | c2fx → ref | 0.870 | 6.18 dB |
| 3200 | c2fx → c2fx | 0.868 (0.803) | 6.31 dB |
| 1600 | ref → ref (baseline) | 0.822 (0.753) | 6.98 dB |
| 1600 | ref → c2x1600 | 0.822 | 7.08 dB |
| 1600 | c2x1600 → ref | 0.823 | 7.03 dB |
| 1600 | c2x1600 → c2x1600 | 0.827 (0.765) | 7.08 dB |

- **Decoders on the same bits**, fixed point against reference: 1.75 dB (3200) and 1.62 dB (1600) mean mel distance.
  The outputs are not bit-identical and cannot be: the phase model and the fixed-point synthesis differ. A bit-exact
  decoder is therefore not the bar. Interoperability is: the same bits must give the same speech parameters.
- **Encoders:** 39 % (3200) and 25 % (1600) of frames are bit-identical to the reference encoder's. By field,
  voicing agrees on 94–95 % of frames, energy on 98 % and LSPs on 94–99 %, but **pitch only on 49–51 %**. That is
  c2fx's documented pitch-tracker gap (its README: octave errors 4.9–5.9 % against a 2 % bar), which c2x1600 inherits.
  It does not show in STOI, but it matters for TX quality, and it must be closed upstream before on-radio TX.
  **Phase 5B correction:** 49–51 % counted *exact* index equality without aligning the two encoders' timing. With the
  timing aligned, the pitch is within ±2 index steps on 72–97 % of voiced sub-frames and octave disagreements are
  0–4 %; on synthetic voices with known pitch c2x1600 is as accurate as the reference encoder (section 10.3).
- **Negative controls** (`hts1a`, 1600) show that the metrics react to the fields that matter. Randomising the LSP
  fields drops STOI from 0.90 to 0.55 (ref) and 0.54 (c2x1600), and the mel distance rises from 5.2 to 11.8 dB.
  Randomising pitch drops STOI to 0.79 for both decoders.
- The reference encoder's output at `c7d739e5` is byte-identical to the vectors c2fx made with Codec 2 `310777b1`.
- STOI and mel distance are not a listening test, and synthetic speech flatters every codec. A listening comparison
  on the radio's speaker is one of the hardware tests (section 8).

c2x1600 unit tests (`bench/test_c2x1600.c`, also under ASan/UBSan, and in CI as `codec2-research`) cover:

- the grids against the codebook files;
- 5,000 pack/unpack round trips;
- 20,000 random frames: deterministic output, with the peak at most 32,767 and no overflow;
- lost frames: two repeats at −2 and −4 energy steps, then a clean fade to silence;
- silence encoding to energy 0, unvoiced.

## 5. Resources on the CK803S (built, not run)

`cross/build_csky.sh` links each configuration bare-metal with the radio's toolchain (csky-elf-gcc 14.2.0, newlib,
`-mcpu=ck803s -mdsp`, `--gc-sections`). The figures are text + rodata, data and bss in bytes. The harness alone is
2,502 / 20 / 508 at O2 and 2,526 / 20 / 508 at Os.

| Configuration | Flash O2 (over harness) | Flash Os (over harness) | Static state (bss, codec only) |
|---|---|---|---|
| c2fx 3200 decoder | 12,906 | 9,586 | 412 dec + 4,504 workspace |
| c2fx 3200 decoder + encoder | 28,364 | 19,830 | 412 + 1,064 enc + 5,392 workspace |
| c2fx + c2x1600 decoders (3200 and 1600) | 14,616 | 11,004 | 512 dec (holds the 3200 state too) + 4,504 |
| c2fx + c2x1600, both directions | 32,352 | 23,236 | 512 + 1,400 enc + 5,392 |
| Reference Codec 2, 3200 + 1600, `-DNDEBUG` | 45,056 | 42,612 | 18,736 B heap (2 modes) |

- **1600 adds about 1.7 KB** of flash (decoder only, O2; 1.4 KB at Os) and 100 B of decoder state to the c2fx
  decoder. Of that flash, the `c2x1600.o` object is 2.7 KB with the encoder.
- **Soft float.** c2fx and c2x1600 use none: no libm, and from libgcc only `__clzsi2` and the 64-bit divide (the 32×32→64 multiplies are inline with `-mdsp`). The libc members in that image (exit, stdio stubs) come from the bare-metal start-up, not from the codec. The reference
  pulls in 11.6 KB of libm, 5.3 KB of libgcc soft float, **single and double precision** (the current DM32 images
  link only single precision), and `malloc`. The CK803S libgcc soft float is GCC's generic C implementation (`fp-bit`),
  which is slower than the hand-written ARM routines. See section 6.
- **Stack** (`cross/stack_depth.py`: worst static path, frames from the prologues, library code included; O2):

| Entry point | Worst path | Bytes |
|---|---|---|
| `c2fx_decode` (3200) | → `c2fx_envelope` → `c2fx_lsp_to_lpc` → `sin_quadrant_q30` | 800 |
| `c2fx_encode` (3200) | → `c2fx_lpc_analyze` → `c2fx_levinson_q52` | 924 |
| `c2x1600_decode` | → `c2fx_envelope` → … | 920 |
| `c2x1600_encode` | → `c2fx_lpc_analyze` → `c2fx_levinson_q52` | 1,100 |
| `codec2_create` (reference) | → `make_analysis_window` (8,264 B frame) → `cosf` → … | 8,936 |
| `codec2_decode_3200` (reference) | → `aks_to_M2` → `lpc_post_filter` → `kiss_fftr` → … soft float | 14,752 + VLAs |
| `codec2_decode_1600` (reference) | same path, 9,788 B own frame | 17,524 + VLAs |
| `codec2_encode_1600` (reference) | → `analyse_one_frame` → `nlp` → `codec2_fft_inplace` → … | 14,240 + VLAs |

  The audio task stack on this radio is 6,144 B. Without AMBE running, 5,820 B of it is free (DM32-Trunking,
  measured on other firmware). c2fx's own Cortex-M4 analysis gave about 440 B for decode. The C-SKY figure here is
  800 B, still well inside the budget. The reference does not fit at all.
- **Heap.** The reference allocates 9,368 B per mode at `codec2_create`, so 18,736 B for both modes. That figure is
  for a 32-bit ARM build under qemu, measured with a counting allocator; it is 9,444 B per mode on the 64-bit host. The RTOS heap's least-free figure on this radio is 4,960 B. c2fx
  and c2x1600 allocate nothing.

## 6. CPU cost (ARM proxy; estimate for the radio)

No C-SKY simulator is available, and the radio was not used. `cross/arm_proxy.sh` counts executed instructions per
frame for soft-float Thumb-2 (ARMv7-A, no FPU) under `qemu-arm`. It runs real speech (`hts1a`) and the reference
encoder's own bit-streams of it, and subtracts an init-only run.

| Operation | c2fx / c2x1600 | Reference | Reference ÷ fixed |
|---|---|---|---|
| Decode 3200, per 20 ms frame | 782,184 | 4,453,740 | 5.7 |
| Encode 3200, per 20 ms frame | 390,809 | 5,205,772 | 13.3 |
| Decode 1600, per 40 ms frame | 1,570,687 | 9,037,141 | 5.8 |
| Encode 1600, per 40 ms frame | 780,711 | 10,389,478 | 13.3 |

- Per second of audio, **1600 decoding costs 1.004× what 3200 decoding costs**, and 1600 encoding costs 0.999× what
  3200 encoding costs. The added dequantisation and interpolation are small next to synthesis.
- **Estimate for the radio, not a measurement.** c2fx's authors measured 3200 decoding on a DM-32UV at 14.7 ms
  average and 18.7 ms peak per 20 ms frame (`-mdsp -O2`), and encoding at 5.7 / 6.0 ms. Scaled by the ratios above,
  1600 would take about **29.5 ms average and 37.6 ms peak per 40 ms frame to decode (74 % / 94 %)**, and about
  11.4 ms to encode. That is the same margin as 3200, so it is equally tight. It holds only if C-SKY scales like the
  ARM proxy between the two modes, which is plausible because they run the same kernels, but it is unproven.
- On the same proxy the reference needs 5.7–5.8× c2fx's instructions to decode and 13.3× to encode. Scaled the
  same way, it would take several times the 40 ms frame on the radio.
- The reference's ratio on ARM *understates* its cost on the radio: ARM's soft float is hand-written assembly, while
  the CK803S uses generic C soft float. The reference is out of the running on memory alone (section 5).

## 7. Workspace sharing

RadioFoundry already shares the codec workspace. While no DMR voice runs, the HR_C7000 AMBE vocoder lends its 7,168 B
state block (`HAL_VOCODER_LEND_BYTES = 0x1C00`, `hal_vocoder_t.lend`). `radio_lend_gather` pools it with the P25/NXDN
blocks, and `radio_m17_lend_place` puts the c2fx workspace, the M17 engine and the codec state and queue there. When
the pool cannot hold voice, M17 runs without voice. DMR voice and M17 are never on air at once, so the two codecs are
mutually exclusive by construction.

What 1600 changes in that reservation (C-SKY `sizeof`):

| Reservation | 3200 only (today) | 3200 + 1600, RX | 3200 + 1600, RX + TX |
|---|---|---|---|
| Workspace (`c2fx_scratch_t`, shared by encoder and decoder) | 4,504 | 4,504 (unchanged: c2x1600 uses the same `sub[2]` buffers) | 5,392 |
| Codec state | 412 dec | 512 dec (`c2x1600_dec_t` embeds `c2fx_dec_t`) | 512 dec + 1,400 enc |
| Voice queue | 512 | 512 | 512 |
| **Total besides the engine** | **5,428** | **5,528 (+100)** | **7,816** |

- RX with 1600 needs only 100 B more than today. That fits wherever the 3200 voice fits now.
- RX + TX does not fit in the AMBE block alone (7,816 > 7,168). It needs the P25/NXDN blocks in the pool, or a static
  reservation (`CONFIG_M17_STATIC_CODEC`), or a smaller encoder state. The encoder keeps a 1,400 B input history: it is
  one 40 ms frame of PCM plus c2fx's pitch-analysis window (`PITCH_SPAN − HOP + 320` samples), which a shorter pitch window or a shared input buffer could trim.
- M17 is half-duplex, so encoder and decoder never run at the same time. The workspace is already one union, and a
  later integration can also overlay the encoder and decoder states (only the decoder's 512 B must survive a short TX).

## 8. Remaining tests on the radio (none done; each needs the operator)

| ID | Test | Pass condition |
|---|---|---|
| C1 | Time `c2x1600_decode` and `c2fx_decode` on the audio task (cycle counter or GPIO toggle), real M17 1600 and 3200 streams, interrupts as in service | 1600: peak < 40 ms per frame with margin agreed beforehand; also record the average |
| C2 | Audio task stack high-water mark during 10 min of 1600 playback | ≥ 1 KB left of 6,144 B |
| C3 | RTOS heap least-free during the same run | above the 2,048 B threshold (c2fx allocates nothing; checks that nothing else moved) |
| C4 | Watchdog idle gap and UI responsiveness while 1600 voice plays, with KISS host link active | no watchdog reset, no missed KISS frames |
| C5 | Listening test: the same 1600 transmission played on the radio speaker and decoded on the PC with `libcodec2` | judged equal or close by the operator |
| C6 | Encode timing (only once TX is allowed and pitch is fixed) | peak < 40 ms per 40 ms frame together with the modulator |

Running these needs an experimental image that links c2x1600, built separately from Alpha 0.2, and flashing it, which
needs the operator's approval. Neither was done in this phase.

## 9. Blockers and next steps

1. **Licence**: the operator decides on the formula-based quantisers (section 3.2), with legal advice. Optionally,
   propose the formula form of the 3200 quantiser to c2fx upstream, which would also settle its own open question.
2. **On-radio timing** (C1) decides whether 1600 is usable. The estimate says it is as tight as 3200 (94 % peak).
3. **Encoder pitch**: c2fx's tracker must be retuned before TX (c2fx upstream).
4. **Integration** in RadioFoundry, as a separate experimental profile:
   - route voice+data (type 3) frames to `c2x1600_decode`;
   - keep the 1600 data half on the existing KISS path;
   - use the lend pool as above.

   Phase 5B status: done in overlay 0005 (`m17link-experimental`). The decoder shares c2fx's memory instead of a lend
   pool, and decode and encode run as two 20 ms halves per frame (bit-exact with the whole-frame calls).
   Build-verified and host-verified; C1–C6 still open.
5. Only after 1–4 pass: a profile with on-radio 1600, with `install_ready` decided at release time.

The host-assisted voice + data mode stays the supported path in the meantime.

## 10. Phase 5B: optimisation, pitch, diagnostics

Phase 5B integrated c2x1600 into `m17link-experimental` (overlay 0005; [profiles](../../firmware/profiles.md)) and
worked on CPU cost and encoder pitch. **Every figure below is from a PC, an ARM emulator or a C-SKY build that was
not run. None is a radio measurement.** Status labels per item are in the
[readiness matrix](../release/READINESS_MATRIX.md) (rows X1, X8–X10).

### 10.1 Profile (ARM proxy, per function)

`research/codec2/cross/arm_profile.sh` runs the same soft-float Thumb-2 build as `arm_proxy.sh` under `qemu-arm` with
an instruction trace, counts every executed instruction by address between begin/end markers around each codec call,
and maps the addresses to functions with `nm`. Input: 11 s of real speech, 1600 decode and encode in 20 ms halves (the
unit the firmware's audio task runs), 3200 per 20 ms frame. Tables: `research/codec2/results/arm_profile/`.

| Per 20 ms of audio (instructions) | Before (4a93292) avg / peak | After avg / peak |
|---|---|---|
| Decode 1600 (one half) | 787,284 / 822,632 | **689,522 / 724,572 (−12.4 % / −11.9 %)** |
| Encode 1600 (one half) | 388,795 / 410,048 | unchanged (encoder not changed) |
| Decode 3200 (frame, reference point) | 789,690 / 822,928 | unchanged |
| Encode 3200 | 391,166 / 411,016 | unchanged |

Where the 1600 decoder's time went (share of the instructions per half):

| Function | Before | After | What it is |
|---|---|---|---|
| `cfft` (c2fx's FFT) | 33.8 % | 38.9 % | 512-point FFT for synthesis and minimum phase |
| envelope DFT (`dft_log_power2` → `dft_paired`) | 29.9 % | 16.4 % | LPC envelope: |A(e^jω)|² on 256 bins |
| `log_power_of`, `exp2`, `log2_sum` | ≈ 10 % | ≈ 18 % | log-power per bin (now a larger share of a smaller total) |

### 10.2 The optimisation

The envelope evaluated the order-10 LPC polynomial at 256 frequencies with a cosine/sine pair per term. `c2x1600_env.c`
(a copy of c2fx's `c2fx_envelope.c`, MIT, attributed) instead evaluates bins *b* and *256 − b* together: their terms
share |cos| and |sin| and differ only in sign by parity, so the even and odd sums are computed once and combined
twice. The cosines come from one 512-entry Q30 table (2 KB of flash; every entry at least 0.01 LSB from a rounding
edge, so the table is reproducible).

- Cost: about −98k instructions per half (−12 %). Flash: C-SKY `-O2` text of the full 1600 codec 34,854 → 38,858 B
  (the table and the paired loop); the firmware image grew 2,484 B.
- Output: not bit-exact with c2fx's envelope (the sums are rounded in another order). On 11 s of speech the decoder's
  output differs by at most 4 LSB (81.1 dB SNR against the previous output, 96 % of samples identical). The new unit
  check 9 compares the two envelopes on 20,000 random sub-frames: harmonic counts equal, amplitudes within 7 Q11,
  spectra within 131 (bounds 8 and 192). The golden decode digest moved from `f9a0285d` to `98eb96fd`.
- Quality: STOI and mel distance against the reference are unchanged to the printed digits (section 4 table).
- Tried and dropped: a 20 KB bit-exact table of every cos/sin product (−11 %, too much flash for the gain).
- Not touched: the FFT. In the firmware the FFT is RadioFoundry's `mbe_rfft` (`-DC2FX_EXTERNAL_DSP`), not `cfft`, so
  its real share on the radio can only be learned there (the debug-link bench's `c2.rfft_cycles` already reports it
  for 3200).

### 10.3 Estimate for the radio and the target

Scaled by the same method as section 6 (c2fx's authors' DM-32UV measurement of 3200: 14.7 ms average and 18.7 ms peak
per 20 ms frame, against the proxy's 789,690 / 822,928 instructions). **This is an estimate, not a measurement.**

| 1600 decode | Before | After |
|---|---|---|
| Average per 40 ms frame | ≈ 29.3 ms | **≈ 25.7 ms** |
| Peak per 20 ms half (the real deadline: the audio task runs one half per 20 ms block) | ≈ 18.7 ms (93 %) | **≈ 16.5 ms (82 %)** |
| Worst case per 40 ms frame (two peak halves) | ≈ 37.4 ms | ≈ 32.9 ms |
| Encode, per 40 ms frame (average / two peak halves) | ≈ 11.3 / 12.0 ms | unchanged |

The Phase 5B target was 25–30 ms worst-case per 40 ms. The average is now inside it; **the worst case, by estimate,
is not** (≈ 32.9 ms). The estimate assumes C-SKY scales like the ARM proxy and that the firmware's FFT costs what
c2fx's does; both are unproven. Only the radio decides (C1 below), and the firmware now measures it itself
(section 10.5). The processor is not overclocked, and nothing here should be read as C-SKY timing.

Next candidates if C1 shows too little margin, in order of expected gain: a radix-4 or split-radix real FFT for the
512-point transforms (the largest share), a cheaper per-bin log power (one `log2` per bin pair), and an envelope on
fewer bins for high-pitched voices (fewer harmonics need fewer bins).

### 10.4 Encoder pitch

`research/codec2/bench/pitch_test.py` builds voiced signals with a known pitch (Rosenberg glottal pulses through three
formants cycling /a/ /i/ /u/, f0 60–390 Hz) in three cases: clean, noisy (15 dB SNR) and telephone band. It runs
both encoders (c2x1600 and the reference Codec 2), finds each encoder's analysis delay (c2x1600 −160 samples,
reference +160), and scores every sub-frame:

| Case | c2x1600 gross / octave / fine | Reference gross / octave / fine |
|---|---|---|
| Clean | 3.1 % / 0.3 % / 0.62 % | 2.4 % / 0.3 % / 0.69 % |
| Noisy 15 dB | 11.7 % / 2.6 % / 0.68 % | 11.4 % / 2.9 % / 0.77 % |
| Phone band | 5.5 % / 2.9 % / 0.64 % | 6.2 % / 2.9 % / 0.68 % |

(gross: more than 20 % off; octave: half or double; fine: mean error of the rest.) On real speech, against the
reference encoder at the aligned timing, the pitch index is within ±2 steps on 72–97 % of sub-frames voiced in both,
within 10 % on 83–98 %, and an octave apart on 0–4 %.

**Conclusion: no tracker change is justified by these tests.** c2x1600's pitch is as accurate as the reference
encoder's on signals of known pitch, and Phase 5A's 49–51 % was a timing artefact (section 4 correction). The test is
a CI gate (`--gate`: octave/gross at most 2 %/6 % clean, 5 %/16 % noisy, 5 %/9 % phone), so a later change cannot make
it worse unnoticed. Synthetic signals are not speech and this is not a listening test: C5 and a TX listening test (C6
with a receiver on a dummy load) remain.

### 10.5 Diagnostics in the experimental firmware

| What | Where (debug link) | Source |
|---|---|---|
| 1600 decode time per half: average (1/16 IIR) and peak, µs | `m17link.c1600_dec_us_avg`, `m17link.c1600_dec_us_peak` | overlay 0005 (new) |
| 1600 encode time per half: average and peak, µs | `m17link.c1600_enc_us_avg`, `m17link.c1600_enc_us_peak` | new |
| Missed deadlines: halves that took ≥ 20 ms | `m17link.c1600_late` | new |
| 1600 frames, losses, flushes | `m17link.c1600_*` (existing counters) | overlay 0005 |
| Codec bench with no RF: 1600 decode of a worst-case frame (all voiced, lowest pitch) and encode, 40 halves each, cycles peak and mean | `c2.c1600_dec_cycles`, `c2.c1600_dec_mean`, `c2.c1600_enc_cycles`, `c2.c1600_enc_mean`, `c2.c1600_dec_crc` (the m17 cal view, after the bench command) | new, `m17_bench.c` |
| 3200 codec bench (cycles, FFT and math hooks) | `c2.*` | RadioFoundry |
| Audio queue: RX underruns and lost frames, TX drops and underruns | `m17v.rx_underruns`, `m17v.rx_lost`, `m17v.last_dropped` (section `m17`); `m17v.tx_dropped`, `m17v.tx_underruns` (section `m17_cal`) | RadioFoundry |
| Watchdog gaps | view `watchdog` (`max_gap_ms`) | RadioFoundry |
| Stack high-water per task, least free heap | view `tasks` (stack free per task, `heap_free`, `heap_min_free`) | RadioFoundry |
| KISS queue | `m17link.ring_drops`, `host_dropped_frames`, `stream_underruns` | M17Link |

The timing wrappers cost two `hal_micros()` reads per half. Host tests drive them with a fake clock
(`m17VoiceC1600Test`: averages, peak, a 21 ms half counted late) and the bench stage with real c2x1600 code
(`m17BenchC1600Test`: 40+40 halves, a yield after each, encodes with the scheduler held, the first half's CRC pinned).

### 10.6 Remaining radio tests, updated

C1–C6 (section 8) stand, with two changes: C1 can now start with **no RF at all** (the debug-link codec bench, then
the `c1600_*` timing lines during reception), and the C1 pass condition is per 20 ms half (peak < 20 ms, with the
margin agreed beforehand; `c1600_late` must stay 0). The operator procedure is in
[RXTX_OPERATOR_TEST_PLAN.md](../release/RXTX_OPERATOR_TEST_PLAN.md).

