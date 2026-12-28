<!-- SPDX-License-Identifier: MIT -->
# LRD-S1: what the DM-32UV can do for slow, long-range data

Hardware and PHY study, 2026-12-27, from `63b7784`. **No radio was flashed, keyed or connected.** Every figure says where it comes from: source, upstream bench (RadioFoundry's measurements), build, HOST (the real code on a computer), SYNTHETIC (a model), ESTIMATED.

## Answer

1. **The radio can send slow FSK today**: four exact frequencies, direct and DC-coupled, by repeating symbols.
2. **It gives the firmware frequency samples, never IQ.** Slowing down the present kind of receiver therefore gains almost nothing.
3. **Adding those samples up gives the phase back, and with it nearly all of the lost gain**: within 1 dB of real IQ in two independent simulators. The levels for 5 % raw bit errors lie about 16 dB (80 symbols/s) and 19 dB (50) under M17's for half its frames. **That is not a gain for messages** (LRD-S3, F-09); for whole confirmed messages see LRD-S2's phase 2.
4. **One unmeasured property decides it**: whether a tone held 20 ms or longer survives the RF chip's frequency correction and the wire between the chips.
5. A second detector beside M17 and HD fits the dedicated profile, not `fp3-full`. Slow signals opened no M17 or HD call in simulation.

Phase 2 built the tool to measure point 4: a receive-only laboratory image and its capture tool, not yet on any radio. **Start at [PHASE3_READINESS](PHASE3_READINESS.md)** (today's FP3.1 and LRD-S2's receiver) and [PHASE2_STATUS](PHASE2_STATUS.md); the installation and recovery package is in [lab-package](lab-package/README.md); next step: part A of [the measurement plan](MEASUREMENT_PLAN.md).

## Pages

| | |
|---|---|
| [RECOMMENDATIONS](RECOMMENDATIONS.md) | candidates, rejections, conflicts in the requirements |
| [HARDWARE_CONTRACT](HARDWARE_CONTRACT.md), [json](hardware_contract.json) | for LRD-S2 |
| [SIGNAL_CHAIN](SIGNAL_CHAIN.md) | every stage, receive and transmit; bandwidths |
| [MODEM_AUDIT](MODEM_AUDIT.md) | the present receiver, with line numbers |
| [WAVEFORM_FEASIBILITY](WAVEFORM_FEASIBILITY.md) | 12 families, 10 rates |
| [AUTOMATIC_DETECTION](AUTOMATIC_DETECTION.md) | recognizing the mode |
| [RESOURCE_BUDGET](RESOURCE_BUDGET.md) | flash, RAM, stacks, processor |
| [BENCH_VALIDATION_PLAN](BENCH_VALIDATION_PLAN.md) | what only a radio can answer; needs equipment not at hand, see MEASUREMENT_PLAN |
| [STATUS](STATUS.md) | where the work stands |

## Run it again

Needs Python 3 with NumPy, SciPy and pytest, and a C compiler. E3 and E7 also need the fetched firmware tree (`firmware/scripts/build_profiles.sh --prepare`; see `docs/development/BUILD_MATRIX.md`). All random numbers are seeded. Set `OPENBLAS_NUM_THREADS=1`.

```bash
python3 -m pytest -q research/lrd/hardware/tests
```

| | Script in `tools/` | Question | Time, 4 cores |
|---|---|---|---|
| E1 | `exp_threshold.py` | sensitivity by rate, deviation, filter and receiver | 5 min |
| E2 | `exp_impairments.py` | high-pass, gain, filter, noise | 9 min |
| E3 | `exp_production.py` | the present receiver: rates, packets, soft values, false calls | 1 min |
| E4 | `exp_detect.py` | detection against false hits | 4 min |
| E5 | `exp_link.py` | the whole chain with all faults | 2 min |
| E6 | `exp_onset.py` | bare carrier before the message | 10 s |
| E7 | `exp_hd_false.py` | does a slow signal open an HD call | 4 min |
| E8 | `exp_packing.py` | does packing make 115200 baud enough | 5 s |
| E9 | `exp_noise_only.py` | what plain noise tells about DC | 35 s |

`quick` shortens E2 to E5 and E7. Model: `path_model.py`. Limits of the model: steady noise only (no fading, no neighbor channel), an assumed filter shape, no phase noise.

External sources, not copied here: a [guide to the FD6818](https://www.glaver.org/blog/UV-17/FD6818.pdf) (machine translation), the [BK4819 application note](https://www.eevblog.com/forum/beginners/bk4819-programming-guide/?action=dlattach&attach=2469533) and [data sheet](https://alfaexploit.com/files/BK4819.pdf). No public data sheet of the HR_C7000 was found.
