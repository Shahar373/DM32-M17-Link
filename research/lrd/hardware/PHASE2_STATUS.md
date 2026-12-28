<!-- SPDX-License-Identifier: MIT -->
# LRD-S1 phase 2: where it stands

**Phase 3, the review of LRD-S2's receiver against today's FP3.1: [PHASE3_READINESS](PHASE3_READINESS.md), [handoff](PHASE3_HANDOFF.md).**

Image: 306,356 bytes flash (34.0 %), 123,400 RAM (58.4 %), sha256 `0ecd0e2fb64ea988f5663341261ff9d05554305f6141c873a4030bf51ac08f95` with the build script's fixed time; built twice, the same bytes. It replaces `e2cb7560…` of `4bd7113`: register 0x4B is read too (LRD-S3's request). S7 rebuilt this image and package 1 and accepted both for a computer (`0b6ad517`; LR-3 pin and LR-4 baud rate open), once LK-2 is corrected; **package 2 does that and has not been reviewed.** The pin stays at `8daa4ddb` until FP3.1's next candidate is accepted.

**Installation and recovery package, for one radio, not approved for use: [lab-package](lab-package/README.md); 117 tests of its own on a simulated radio. Review of LRD-S2's phase 2: [S2_PHASE2_REVIEW](S2_PHASE2_REVIEW.md).**

A receive-only laboratory image of FP3.1's firmware that records the raw discriminator, and the computer's side of it. **Compiled, host-tested and simulated. Never on a radio: no flash, no port, no RF.**

| | |
|---|---|
| Branch | `research/lrd-hardware-phy`; only `research/lrd/hardware/` differs from `63b7784` |
| FP3.1 studied and built | `8daa4ddb5f11aec2df8e5ce5aa0d7b622db7b9f8` |
| RadioFoundry | `56417e3ea1660122d5911e94bd4f761efbc46b74`, unchanged |
| Capture format for S2 | **LRD-CAPTURE-V1 at `9ca490a409c4340c389b1aff5f7f0a1a90da23c2`** |
| Hardware contract | revision 1.4 |

| Page | Answers |
|---|---|
| [FP31_COMPATIBILITY](FP31_COMPATIBILITY.md) | what changed, who owns the port, production images identical |
| [DIAGNOSTIC_ARCHITECTURE](DIAGNOSTIC_ARCHITECTURE.md) | what was built, the command, **how to build** |
| [RX_CAPTURE_PATH](RX_CAPTURE_PATH.md) | the tap point; what lies before it |
| [TRANSPORT_FEASIBILITY](TRANSPORT_FEASIBILITY.md) | 115200 is too slow for continuous capture; what fits |
| [RX_ONLY_AUDIT](RX_ONLY_AUDIT.md) | can it transmit |
| [RESOURCE_BUDGET_PHASE2](RESOURCE_BUDGET_PHASE2.md) | flash, RAM, stacks |
| [MEASUREMENT_PLAN](MEASUREMENT_PLAN.md) | what one radio can show now, what waits |
| [capture-v1/SPEC](capture-v1/SPEC.md) | the file format |

## What is behind each claim

| Claim | Compiled | Host test | Simulated | On a radio |
|---|---|---|---|---|
| Samples unchanged from the modem's memory to the file | yes | real driver on simulated registers; real ring and command code | cable with faults | **no** |
| Losses counted, never hidden | yes | 6,000 random steps against a model | yes | **no** |
| Continuous capture from 230400 baud | yes | | yes | **no** |
| 5.1 s and 12.2 s without a gap at 115200 | yes | | yes | **no** |
| Nothing that starts a transmission, locks hold | yes, image inspected twice | yes | | **no** |
| FP3.1's images are unchanged | four profiles, byte for byte | | | |
| A high-pass shows in plain noise | | | model of the path | **no** |

## Not tested, assumed

1. The cable and the radio's serial pin above 115200 baud.
2. Interrupts are never more than 47 ms late.
3. The codec's memory window is free when the codec is not loaded (from the memory map and the source).
4. The receive copy runs without end on a DMR channel with no signal, as it does for M17.
5. The AFC bit in 0x73 does what the public notes say on this chip.
6. Both radios' RF set-up, A or B, is unknown; the image reads it out.
7. The radio's loader takes the image as it takes FP3.1's. The [laboratory package](lab-package/README.md) was tried on the loader's simulated radio only; the updater does not know the image.

## Tests

```bash
OPENBLAS_NUM_THREADS=1 python3 -m pytest -q research/lrd/hardware/tests
```

105 tests: 61 of the capture and the locks, 33 of the file format, 11 of phase 1. In the patched firmware tree also RadioFoundry's own HR_C7000 and FD6818 tests (13,416 checks and two suites) the tap's (159 checks) and the display mark's; `build_lab.sh ... check` runs them.

| Asked for | Where |
|---|---|
| exact round trip, order, limits, random, clicks, wraparound | `test_lab_capture.py`: every sample, values are untouched, numbers go round; `test_capture_v1.py` |
| damaged and missing blocks, partial reads, short writes | faults of the cable: nothing lost |
| overruns, restart, retune | real losses: said, with their size when it can be known |
| transmit inhibition | locks, allowed requests, refusal to start |
| production builds | `build_lab.sh ... prod` |
