<!-- SPDX-License-Identifier: MIT -->
# Status, phase 4A

2026-12-29. Everything that a computer without a radio can do in this phase is done.

| Asked for | State | Label |
|---|---|---|
| 1 Trial build against candidate 4 | done: the same bytes are added as in phase 3 | BUILD |
| 2 Flash, RAM, stacks, alignment | done, differences listed | BUILD |
| 3 Switch off, images identical | done, 4 of 4 profiles | BUILD |
| 4 Receive-only prototype | done, +17.6 KB flash, +3.6 KB RAM | BUILD, HOST |
| 5 Three scheduling strategies | done; **30 % in every block is not shown for any** | COUNTED, ESTIMATE, SIMULATION |
| 6 Timing instrumentation | designed, built, tested with a made-up clock | BUILD, HOST |
| 7 Whole transactions | done; budgets hold on a free channel, **not with FP3.1's wait and a 2.9 s window** | SIMULATION |
| 8 Two-constant alternative | evaluated, **not adopted** | SIMULATION |
| 9 Document for S7 and LRD-S3 | [INTERFACE_S7_S3](docs/INTERFACE_S7_S3.md) | – |
| 10 Windows package | [LRD-LAB-4.zip](windows-lab/README.md); **never tried on Windows** | HOST |

**Not done, on purpose:** transmitter in the firmware, menus, stored settings, protocol changes, a decision between the strategies, an adopted 2.0 s window.

**No radio, SDR or transmission was involved.** Phases 1 to 3 are unchanged.
