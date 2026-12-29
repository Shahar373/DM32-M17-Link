<!-- SPDX-License-Identifier: MIT -->
# Does the phase 3 receiver still fit candidate 4?

**Yes. The same bytes are added as in phase 3, no stack got shorter, and with the switch off all four images are byte for byte the candidate's.** All of it is BUILD evidence. No image was flashed.

| Pinned | |
|---|---|
| Firmware | FP3.1 candidate 4, `83e6afc93886c21ca086c97ae0d1b973089e3027`, clean checkout, its own `build_profiles.sh`, its own compiler |
| Phase 3 | `1ee6e93b6c0e340a1a68539bfe557910f52bbf72`, files unchanged |
| Hardware contract | S1, revision 1.3, `b4627bf5`. Phase 3 used 1.2. By its own words 1.3 changed no hardware value, so nothing of phase 3 has to be done again |

`results/runs.json` names contract 1.0 (`dd8d7de`) beside each simulation: phase 1's shared recorder writes the file it was built on. S1 lists every later change. Fields were added and one number was corrected, the spare stack, which no simulation uses. So the runs stand under 1.3.

## The candidate itself, built here

| Profile | Flash | RAM | SHA-256 | Published hash |
|---|---:|---:|---|---|
| `m17link-dedicated` | 689,124 | 170,744 | `210b4403…e0fe` | equal |
| `m17link-fp3-full` | 764,240 | 177,280 | `612b76f2…11cf` | equal |
| `m17link-engineering` | 714,160 | 172,240 | `94be9319…41b2` | equal |
| `m17link-hd-ref` | 552,276 | 164,504 | `fc6bb4a9…e88c` | none is published, so nothing to compare |

Source: [candidate.json](../results/candidate.json).

## The whole K9-tight trial: receiver, sender, transaction

`phase3/integration/trial.py`, unchanged, on `m17link-dedicated`.

| | Phase 3, `65a1c43` | Candidate 4 | Difference |
|---|---:|---:|---:|
| Flash without LRD | 688,836 | 688,924 | +88 |
| Flash with `k9-tight-static` | 710,412 | 710,500 | +88 |
| **Flash that LRD adds** | **21,576** | **21,576** | **0** |
| RAM without LRD | 170,736 | 170,744 | +8 |
| RAM with `k9-tight-static` | 174,608 | 174,616 | +8 |
| **RAM that LRD adds** | **3,872** | **3,872** | **0** |
| Left to the 85 % line, flash | 55,540 | 55,452 | −88 |
| Left to the 85 % line, RAM | 5,129 | 5,121 | −8 |

The 88 and 8 bytes are the candidate's own (its stream-end change). The trial's "without LRD" is 200 bytes smaller than the official image because the trial passes no version text; no comparison mixes the two.

The numbers left to the line are not free to spend: other work of FP3.1 draws on them too.

## Stacks

Static analysis by the firmware's own `stack_check.py`, with its 128 B margin taken off.

| Task | Deepest chain | Free | Phase 3 | Deepest chain through LRD |
|---|---:|---:|---:|---:|
| `dmr` (the modem's) | 1,156 | 696 (floor 676) | 696 | 392, leaves 1,460 free |
| `radio`, phase 3's hook in `radio_m17_poll` | 2,092 | 816 | 816 | 2,088 |
| `radio`, phase 4's hook in the task's loop | 2,092 | 816 | – | **660** |
| `ui`, `host` | | 1,148 and 1,256 | the same | – |

S1 had asked for the poll to leave `radio_m17_poll`. Phase 4 did that. Frame by frame: [stack/](../results/stack).

A note on the 696 bytes: S1 has since published revision 1.4, which corrects what the figure means. It is how much the *deepest* path may grow. A call that stands beside that path, as LRD's does, has more. Pinned here is 1.3, as asked; 1.4 changes no result on this page.

## Memory placement

| Build | LRD's block | Bytes | Address | Aligned to |
|---|---|---:|---|---:|
| Phase 3's trial | `mem` | 3,332 | `0x256d0` | 16 |
| Receive only | `s` | 3,336 | `0x2557c` | 4 |
| Receive only, with timing | `s` | 3,472 | `0x2557c` | 4 |

Four bytes is all the code asks for: it holds nothing wider than 32 bits. The large blocks of the firmware (`pool`, `codec_mem`, `state`, `app`) keep an alignment of at least 8 in every build. The linker moves them, and candidate 4's rebuilt addresses are in [alignment.csv](../results/alignment.csv). HD DATA's `pool` keeps its size and is not touched.

## Switched off, nothing changes

The overlay was applied and left off. The candidate's script then built all four profiles from nothing. **4 of 4 images are identical** ([disabled.json](../results/disabled.json)). After each build the tree was checked to still hold the whole overlay, and at the end the overlay was taken out and the tree's checksum was what it had been.

Two traps were found, and both concern any overlay of S7:

1. **One added line changes the image.** `configASSERT` stores its line number, and the first version had added lines above one in `radio_task.c`. One byte of `m17link-dedicated` differed although the overlay was off. The hook now stands on a line that exists anyway, and a test watches that no line is added there.
2. **The build script silently undoes changes to files the project owns.** It copies `firmware/rf_tree` over the tree before every build. An earlier run of this proof was therefore empty for one of the six files, `m17hd_view.c`: the change had vanished before the compiler came. The proof now patches a copy of the checkout too, and stops if any part of the overlay is missing after a build. In a real integration the change to `m17hd_view.c` belongs in `firmware/rf_tree`, the other five in `firmware/overlays`.

## Where else it would fit

Sums, not builds: the bytes of the whole trial added to the other profiles.

| Profile | Flash | RAM | Under both lines |
|---|---:|---:|---|
| `m17link-dedicated` | 710,700 | 174,616 | yes (built) |
| `m17link-engineering` | 735,736 | 176,112 | yes, by sum |
| `m17link-fp3-full` | 785,816 | 181,152 | **no, neither** |

The lines are 765,952 bytes of flash and 179,737 of RAM.
