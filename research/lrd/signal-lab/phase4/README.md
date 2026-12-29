<!-- SPDX-License-Identifier: MIT -->
# LRD-S2, phase 4A: does the receiver fit candidate 4?

Phase 3's 50-symbol/s receiver, unchanged, against the exact frozen firmware `83e6afc` (FP3.1 candidate 4), and a receive-only prototype beside the ordinary modem. **Built, counted and simulated. Nothing was flashed, sent or measured on a radio.** Nothing outside this folder was changed.

| Page | Answers |
|---|---|
| [docs/INTERFACE_S7_S3.md](docs/INTERFACE_S7_S3.md) | **start here**: the summary for FP3.1-S7 and LRD-S3, decisions, open questions |
| [docs/BUILD_COMPATIBILITY.md](docs/BUILD_COMPATIBILITY.md) | flash, RAM, stacks, alignment, images with the switch off |
| [docs/RECEIVE_ONLY.md](docs/RECEIVE_ONLY.md) | the prototype and its interface |
| [docs/SCHEDULING.md](docs/SCHEDULING.md) | three ways to share the processor |
| [docs/TIMING_INSTRUMENTATION.md](docs/TIMING_INSTRUMENTATION.md) | how a radio's real load would be measured |
| [docs/TRANSACTIONS.md](docs/TRANSACTIONS.md) | whole transactions in 30, 18, 18 and 23 s |
| [docs/FADING_ALTERNATIVE.md](docs/FADING_ALTERNATIVE.md) | the two-constant alternative, not adopted |
| [windows-lab/README.md](windows-lab/README.md) | the Windows package |
| [STATUS.md](STATUS.md) | done, not done |

Labels: BUILD (the firmware's compiler), COUNTED (instructions), ESTIMATE (cycles), HOST, SIMULATION. There is no HARDWARE result of this work; two figures measured by others are quoted as such.

## Running it

```bash
./run.sh setup
```

```bash
./run.sh test
```

The rest needs the firmware's compiler and trees:

| Variable | What |
|---|---|
| `M17LINK_FP31` | a clean checkout of `83e6afc93886c21ca086c97ae0d1b973089e3027` |
| `M17LINK_FW_WORK` | its build folder, made by the checkout's own `fetch_toolchain.sh`, `fetch_radiofoundry.sh` and `build_profiles.sh` for all four profiles; the last one's output for `m17link-dedicated` saved there as `dedicated.log` |
| `M17LINK_FW_TREE` | `$M17LINK_FW_WORK/pr` |
| `CSKY_BIN` | `$M17LINK_FW_WORK/toolchain/opt/csky-elf/bin` |

`./run.sh` without a word lists the steps. The overlay is put into that build folder and taken out again; never point it at a tree you ship from. Without the variables the tests that need them are skipped, and pytest says so.
