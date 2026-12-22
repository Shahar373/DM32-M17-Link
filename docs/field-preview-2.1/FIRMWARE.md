<!-- SPDX-License-Identifier: MIT -->
# FP2.1 firmware: channel operations, kept preferences, diagnostics

Profile `m17link-preview-rc2-fp21`: FP2 (`m17link-preview-rc2-fp2`) plus one switch, `CONFIG_M17LINK_FP21` (overlay 1800 and
`firmware/rf_tree`). Evidence: HOST, SIMULATION and BUILD. **Nothing in FP2.1 has run on a radio.**

## One implementation out of two

`feature/fp2-channel-management` (`af76282`, green CI) and `feature/fp21-firmware-operations` (`1c509b2`, firmware job failed)
built the same features separately. They could not both be merged: each wrote its own "version 3" record.

| Part | Taken from | Why |
|---|---|---|
| Record codec, validation of the reporting block as a whole, storage port | af76282 | green CI; checked by the reporting policy's own `m17l_rcfg_check` |
| Device role, retry 60 s after a failed write, too-long and later-version areas locked, area checked again at the write | 1c509b2 | stronger |
| Settings key `0x8D17` | 1c509b2 | RadioFoundry assigns 0x0001 to 0x7FFF and leaves 0x8000 to 0xFFFE for development; `0x7D17` (af76282) is read for migration only |
| Channel in a zone: refuse, naming the zone | 1c509b2 | each step is one journaled write. af76282 emptied the zones first, and a power cut could leave that half done |
| Guards on fallback references, removing from a zone, deleting a zone | 1c509b2 | af76282 had none |
| Stored channel, dual watch's stored channel, built-in set, transmit and scan | af76282 | 1c509b2 checked only the running state |
| Check and delete under one storage lock | af76282 | nothing can start to refer to the channel in between |
| Live callsign validity, latest report, Hebrew fixes | 1c509b2 | only there |

FP2 itself has neither feature: af76282 had added them to the FP2 profile, and that was not taken.

## Channels and zones

| Operation | Where | Refused when |
|---|---|---|
| Delete channel | Channel editor, then confirm (default No) | tuned, stored as current, chosen for dual watch, a fallback, in a zone, the last usable one; transmitting or scanning; a write is pending; built-in or another firmware's codeplug |
| Remove from zone, delete zone | Zone screens | it would remove the active channel or zone, or the last usable channel |
| Duplicate, reorder | RadioFoundry (Save as new, Move up / down) | |

## Kept preferences

| Kept | Off or unset after every start |
|---|---|
| Gateway callsign, report format, mode and intervals, device telemetry, low-battery policy | Location sharing, the confirmation of its destination |
| Device role | Host TX, Remote TX |
| Ask for receipts, message route, keypad layout, final letters, notices | Answering receipts, sharing battery |

- The record has no field for the right column, and a tag for one of them is ignored when read.
- Written once a change has held for 3 s, not while transmitting. Nothing is written at start.
- A damaged record gives defaults and is replaced at the next change. A newer record or area is left alone.

### Record (version 4)

`M17S`, version, length, tag / length / value, CRC-32; one key of RadioFoundry's journaled codeplug settings area.

| Version | Written by | Read as |
|---|---|---|
| 1, 2 | the Phase 11.9 prototype (tests only) | migrated |
| 3, report whole (tag 8, 22 bytes) | af76282, key `0x7D17` | migrated |
| 3, report split (tags 8 to 18, role 19) | 1c509b2, key `0x8D17` | migrated |
| 4 | FP2.1: report whole and role | current |

The two version 3 layouts differ in the length of tag 8, so neither can be taken for the other. FP2 (`4720bd3`, the flashed image) has
no record at all: FP2.1 starts from defaults on it, and going back to FP2 leaves the key unused and unharmed.

## Diagnostics

Reporting statistics show the Gateway and the latest report: waiting, sent or not sent, with its age. "Sent" means that this radio
transmitted it, never that a station received it. Address fields say "Valid M17 address" or "Not valid yet" while typing.

## The CI failure `m17l_set_encode not linked`

`sync_tree.sh` copies our sources into the tree on every run of `build_profiles.sh`; overlays are applied once. Overlays 1810 and 1820
changed files that `sync_tree.sh` owns, so a second run on the same tree put the unpatched files back and the linker dropped the
unused feature. CI always makes a second run; the author's fresh tree did not. That is also the whole size difference: 759,268 B
fresh, 756,088 B in CI. The gate was right to stop it.

Fix: those changes are in `firmware/rf_tree`, and `build_profiles.sh` refuses an overlay that touches a file we own. No earlier overlay did.

## Build (BUILD_VERIFIED)

| | FP2 at `4720bd3` | FP2 here | FP2.1 | Limit |
|---|---:|---:|---:|---:|
| Flash | 753,412 B | 753,440 B | 759,684 B (84.30 %) | 901,120 B |
| Static RAM | 178,584 B | 178,584 B | 179,152 B (84.72 %) | 211,456 B |

Free stack is equal in FP2 and FP2.1, and every task is above its floor: ui 640, radio 716, start 676, host 1,228, input 396, audio 1,620,
dmr 688, dmrrf 436, gps 988, timer 532, idle 120, start-up 1,544, irq 1,496 (static analysis, not measured at run time).

The FP2 image built here is not byte-identical to the flashed one. The text generator keeps one byte for every text key in the sources,
used or not, so FP2.1's keys renumber FP2's 1,891 texts. For the flashed image itself, build `4720bd3`:
it gives SHA-256 `c485a56363ced9d5322a00e30c9797e1295632d851570acdd8648fb730e0c34e` again.

## Tests

| What | Command |
|---|---|
| Guards on the real codeplug, power cut at every unit | `make -C tests/host run-chguard` (prepared tree) |
| Record store: restart, power cuts, damaged and later areas, migration | `make -C tests/host run-prefskv` |
| 22 English scenes, 6 Hebrew renders | `make -C tests/host run-m17l-fp21` |
| FP2 scenes unchanged | `make -C tests/host run-m17l-fp2` |
| Record codec and migration, report result | `ctest --test-dir build -R "m17l_settings\|m17l_rtx"` |

## Open

- Hardware: everything here. See [HARDWARE_COMMISSIONING.md](HARDWARE_COMMISSIONING.md).
- A release needs a settings key assigned by RadioFoundry; development keys must not ship in one.
- A change made less than 3 s before power-off is lost. Restoring a codeplug can remove the record.
