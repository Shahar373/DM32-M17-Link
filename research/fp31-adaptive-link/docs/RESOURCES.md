<!-- SPDX-License-Identifier: MIT -->
# Resource estimates

**No time was measured on a DM32.** Sizes: compiled for CK803S with `-Os` (`native/build.sh`). Times: estimates scaled from the earlier study.

| Part | Flash | RAM | Stack | Time per 40 ms frame |
|---|---|---|---|---|
| Long-range decoder | 842 B + 164 B helpers | 1,616 B work area | 120 B | about 2.5 ms (124 steps, three generators; an HD frame has 183 and is estimated at 2.9 to 3.7 ms) |
| Long-range encoder | 280 B | none | 60 B | small |
| Controller and report | 400 B | 20 B a peer | 20 B | none |
| MBE 2400 decoder | up to 14.5 KB, much of it shared with IMBE; **overlap not measured** | not measured | not measured | 2.1 to 2.7 ms per 20 ms |
| MBE 2400 encoder | up to 13.2 KB, same remark | not measured | not measured | not measured |
| Recognition | under 300 B (guess) | 100 B | | HD and long-range decoders both run until the call opens: about 6 ms per 40 ms |
| Robust position | decoder can share code | 736 B soft values (4 frames) | | one short decoder run per frame and copy |
| Robust text, 80 B | | 2,208 B (12 frames) | | |

`m17link-fp3-full` has 1,800 B of flash and 2,457 B of RAM under its 85 % lines, and the UI stack is 28 B above its floor. **Nothing here fits that image except
the controller.** The dedicated profile's proposed gate (32 KiB flash, 8 KiB RAM free) would hold it, even with no codec code shared. The decoder's work area could
borrow the HD Viterbi's, as only one runs at a time.

Must be measured first: HD decode plus long-range decode in the radio task, and MBE 2400 encode. The HD step alone is estimated at 19.4 to 24.6 ms per 20 ms.
