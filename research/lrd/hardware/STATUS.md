<!-- SPDX-License-Identifier: MIT -->
# LRD-S1 status, phase 1

Phase 2: [PHASE2_STATUS](PHASE2_STATUS.md). Phase 3: [PHASE3_READINESS](PHASE3_READINESS.md).

Branch `research/lrd-hardware-phy`, from `63b7784` (`integration/field-preview-3.1`). Nothing outside `research/lrd/hardware/` is changed. No radio, no RF.

| Milestone | State |
|---|---|
| Early contract for LRD-S2 | done, commit `a571930` |
| Signal chain, modem audit, resources | done |
| E1 threshold, E2 impairments, E3 production receiver, E5 full chain | done |
| E4 detection (2 h of noise), E6 carrier start, E7 false HD calls (13 h) | done |
| Waveforms, detection, bench plan, recommendations, contract 1.0 | done |
| Bench | **not started**: needs the owner and a bench image (separate task) |

Open without hardware, left to S2: fading, coding, text. Left out here: HD DATA in the false-call test, two slow detectors at once, a compiled whole receiver.
