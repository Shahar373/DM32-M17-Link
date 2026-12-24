<!-- SPDX-License-Identifier: MIT -->
# Adaptive link research: constraints and acceptance criteria

2026-12-24. Session S5, branch `research/fp31-adaptive-link`, directory `research/fp31-adaptive-link/` only. No production code
imports it; it modifies no firmware, overlay, gateway or SDK file.

## The negative result that stays on record

[ADAPTIVE_LINK_PROTOCOL.md](../../research/m17link-hd-voice-data/ADAPTIVE_LINK_PROTOCOL.md): a controller choosing among three
**data** rates, **SIMULATION**, 40 runs of 10 minutes. Verdict: do not build automatic adaptation yet. Goodput in bit/s:

| Scenario | best fixed | adaptive | difference |
|---|---|---|---|
| steady strong | 5,071 | 5,029 | −1 % |
| threshold ±2 dB | 3,094 | 2,331 | −25 % |
| shadowing ±6 dB | 3,785 | 3,271 | −14 % |
| interference 7 s of every 35 s | 4,008 | 2,352 | **−41 %** |

The files there are not edited. That study measured **data goodput only**: no voice intelligibility, no voice-to-data fallback,
no two-way or asymmetric link, no lossy feedback, no false sync, no late entry, no resource cost, and independent frame loss
rather than fading. It therefore says nothing for or against speech adaptation, and nothing on air was measured.

## Two different questions

| Question | Measure | Priority |
|---|---|---|
| Can the two users understand each other, both ways? | intelligibility and time without speech | **first** (PD-50…52) |
| How much data gets through? | goodput, delivery, latency | second |

A lower codec bit rate is **not** assumed to improve sensitivity or range. It helps only through the coding gain of the whole
frame on the same waveform (symbol rate cannot rise above 4,800 sym/s on this radio). Each mode's threshold is computed with its
own framing and sync, and near threshold the real receiver delivered fewer HD frames than the ideal-timing model (K2).

## Required study design

- **Architectures:** A symmetric, B independent per direction, C hybrid. Baselines: every mode fixed (HD, Standard, Long Range, Robust Data).
- **Same conditions:** every policy and baseline runs the same seeded channel traces; seeds and code version are in the results.
- **Scenarios:** steady strong/weak, slow fade, threshold ±2 dB, shadowing, periodic and random interference, **asymmetric** (≥6 dB
  difference), one direction dead, **missing feedback** (0, 50, 100 %), **stale** feedback, corrupted feedback, **late entry**, **false
  sync** on noise and on other traffic, **reboot** of either side mid-call, unknown-mode peer.
- **Feedback** travels over the simulated channel with its own air time and loss. An estimate of the channel is used only with the
  noise the radio's metric really has; where that is unknown, sweep it.

## Acceptance criteria (proposed; the owner may change them before runs start, not after)

| ID | Criterion |
|---|---|
| AR-1 | Primary metric: share of talk time in which speech is usable **in each direction**, with the frame-loss-to-usable mapping stated and its source; also longest gap |
| AR-2 | No scenario is more than **5 %** (relative) below the best fixed mode on AR-1; this includes interference |
| AR-3 | At least **two** of the asymmetric/fading scenarios are **≥10 %** better than every single fixed mode |
| AR-4 | A receiver identifies the mode of every accepted transmission; wrong-mode decode ≤ 1 in 10⁴ transmissions; false sync rate not higher than standard M17's in the same model. B and C are not preferred without this |
| AR-5 | Late entry: speech within 1 s of joining, in every mode |
| AR-6 | With feedback lost: falls back to the control mode within a stated time and stays; never steps up on local RSSI |
| AR-7 | Recovery to the right mode within 10 s after a fault ends; after reboot, control mode |
| AR-8 | Stability: ≤ 6 mode changes per minute in steady and threshold scenarios; no A↔B oscillation faster than the hold time |
| AR-9 | Cost: flash, static RAM, worst stack and per-frame time estimated against the budget of [RESOURCE_BUDGET.md](RESOURCE_BUDGET.md), labelled as estimates; no DM32 timing exists |
| AR-10 | Voice loss → text and location; total loss reported separately from working data (PD-62) |
| AR-11 | The adaptive controller never keys the radio or changes power, frequency or bandwidth |

Passing these in simulation permits a **proposal** for FP3.2. It does not permit firmware integration or an over-the-air claim.
