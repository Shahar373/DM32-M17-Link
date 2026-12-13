<!-- SPDX-License-Identifier: MIT -->
# Codec 2 1600 optimization report (Session 2)

Rule followed: bit-exact only, one change at a time, keep or revert on measured evidence, reference CRCs never
changed (1600 `0xdf13a4ab`, 3200 `0xa64ba7a2`). No non-bit-exact change was made, not even in an experimental
profile.

**Result: no decoder speed-up is shipped.** Two bit-exact candidates were measured and rejected. One diagnostic A/B
(FFT in RAM) is built and waits for the radio. The reason is that the radio has not yet told us where the time goes
(CODEC2_PERFORMANCE_AUDIT.md, H1 to H5); optimizing the arithmetic before that would be guessing.

## 1. Gate added first: golden test (HOST_VERIFIED)

`research/codec2/bench/golden.sh` builds `c2x1600_golden` and checks bit-exact output on four inputs. Any change to
the decoder must leave all four digests unchanged at `-O2`, with the radio's DSP options (`--radio-dsp`) and under
ASan/UBSan (`--sanitize`).

| Input | Frames | Expected |
|---|---|---|
| bench frame (the radio's C1a input) | 1 | crc0 `0xdf13a4ab`, digest `0xfd370533` |
| random bit patterns | fixed seed | `0x1ebe74f4` |
| parameter sweep | | `0x2d8e0060` |
| speech (hts1a + hts2a + kristoff, encoded by the reference) | 275 | `0x25931957` |

All three variants pass at commit fef59f1.

## 2. Experiments

| # | Change | Bit-exact | Measured (host, instructions per decode) | Decision |
|---|---|---|---|---|
| E1 | Quad-symmetric DFT in the envelope stage (exploit the symmetry of the real input) | yes | **+3.7 %** (more index arithmetic than it saved) | REVERTED |
| E2 | `noinline` on the pole-pair helper, to shrink the hot loop | yes | about −0.1 %, within noise | REVERTED (not worth a change) |
| E3 | FFT kernels (`twiddled_butterflies`, `cfft`, `mbe_irfft`, `mbe_rfft`) in `.ramfunc` | yes (same code) | none on the host by design: it targets flash wait states only the radio has | KEPT as diagnostic profile `m17link-c1a-ramfft` (`CONFIG_M17LINK_FFT_RAM`, overlay 0102). RAM +1.2 KB. Not in any release profile |

The FFT placement is checked at build time: `build_profiles.sh` fails the ramfft profile unless the four functions
link at RAM addresses.

## 3. What comes next, depending on the radio

| Radio result | Next step | Bit-exact |
|---|---|---|
| Own time drops clearly with E3 | Put the FFT (and if needed the envelope loop) in RAM in the release profile. Budget: about 1.2 KB of RAM per 1 KB of code (FIRMWARE_MEMORY_AUDIT.md) | yes |
| Peaks are preemption (`c16.steal_by` = `dmr` or another task) | No codec change. Scheduling change (RTOS_TIMING_AUDIT.md) | n/a |
| Own time over target in both images | Reduce FFT work: the envelope computes a full FFT per subframe; a smaller transform or a shared one is a candidate, each tried alone against the golden gate | must stay bit-exact, else a separate experimental profile with documented quality impact |

## 4. Not done, on purpose

- No change to the reference values, the bitstream or the 1600 frame layout.
- No reduced-quality mode. A non-bit-exact path would need its own `CONFIG_` switch, its own profile and a quality
  measurement (VOICE_QUALITY.md) before anyone hears it.
- No change to 3200; it stays the voice default.
