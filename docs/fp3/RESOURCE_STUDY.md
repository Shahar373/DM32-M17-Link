<!-- SPDX-License-Identifier: MIT -->
# FP3 resource study (DM-32UV)

2026-12-23, branch `claude/focused-gauss-t9loxu`, on FP2.1 (`144fffb`). Compared with `feature/hd-live-prototype` (`b62baa5`) and
`feature/hd-data-prototype` (`781f17c`).

**No image from this study has run on a radio.** Sizes are BUILD results (GCC 14.2.0, RadioFoundry `56417e3e`), stack figures are static analysis,
tests are HOST or SIMULATION. Nothing was flashed or transmitted, and no production profile changed.

## Result

| | Flash | Static RAM | Within the 85 % plan |
|---|---|---|---|
| FP2.1, `m17link-preview-rc2-fp21` | 759,684 B (84.30 %) | 179,152 B (84.72 %) | yes, 6,268 B / 585 B left |
| **`m17link-fp3-base`: the same functions** | **710,792 B (78.88 %)** | **173,320 B (81.97 %)** | yes, 55,160 B / 6,417 B left |
| Saved | **48,892 B (47.7 KiB)** | **5,832 B (5.7 KiB)** | |
| FP2.1 + HD voice receiver + IMBE encoder + HD DATA | 784,560 B (87.07 %) | 184,696 B (87.34 %) | **no**, 18,608 B / 4,959 B over |
| **The same features on `fp3-base`** | **735,672 B (81.64 %)** | **173,464 B (82.03 %)** | yes, 30,280 B / 6,273 B left |
| Saved | **48,888 B (47.7 KiB)** | **11,232 B (11.0 KiB)** | |

The targets were 40–60 KiB of flash and 8–12 KiB of RAM. Flash is reached without taking out a function. RAM is reached for the combined firmware:
5.7 KiB is freed now, and 5.3 KiB is memory that HD DATA then does not need. On FP2.1's functions alone the RAM saving is below the target.

The limits: application flash 901,120 B, main RAM 211,456 B; the plan uses 85 % of each (765,952 B and 179,737 B).

## What was changed

Four switches in overlay 2000, all off by default. Only the new experimental profile `m17link-fp3-base` turns them on.

| Switch | Flash | RAM | How | Trade-off |
|---|---|---|---|---|
| `CONFIG_M17LINK_SMALL_LIBC` | −29,660 | −784 | Only three source files call `snprintf`. An integer `snprintf` and a short `strstr` ([m17link_libc.c](../../firmware/rf_tree/core/m17link/m17link_libc.c)) replace newlib's. Newlib's brings floating point, `malloc`, streams and signals for text that has only integers and strings | `%f`, `%lld`, `%p`, `%+d`, `%#x` and `%*d` print `%?`. The firmware uses none of them. The build fails if newlib's formatter comes back, and a [test](../../tests/memory/test_small_libc_formats.py) reads every format string |
| `CONFIG_M17LINK_HE_COMPACT` | −19,456 | 0 | The 23 commonest Hebrew letters take one byte in the menu catalog instead of two. Stored, typed, sent and received text stays UTF-8 | Menu text in the debug link's `ui.toast` and `ui.banner` is no longer UTF-8 (the tool already showed it as unreadable). One screen changes, for the better: see below |
| `CONFIG_M17LINK_COLD_RAM` | 0 | −5,056 | Nine buffers of ordinary tasks move to the part of the modem SRAM that RadioFoundry already uses for such buffers | That part is then 92 % full (928 B left). RadioFoundry checked it on a radio with codec 047 only; **these buffers are not verified on hardware** |
| `CONFIG_M17LINK_SHARED_POOL` | +164 | +8 | The Audio Test's 8 KB recording buffer becomes a block with one owner at a time ([m17l_pool.h](../../firmware/apps/m17l_pool.h)). HD DATA can use it, which avoids 5,396 B | While HD DATA holds the block, the Audio Test does not open, and the reverse. Nothing changes until HD DATA exists |

Single figures are each against FP2.1; they do not add up to the byte.

**Moved buffers:** debug log (2,048), contact scan (768), two settings slots (256 each), talk target list (432), key labels (360), diagnostics (308, 308, 320).
None is read by an interrupt, the audio, the modem or the codec. The debug link's reply buffer (1,032) was on the list and was **rejected**: the
UART interrupt reads it while sending.

**The screen that changes:** on "Radio and link counters" FP2.1 shows "מסגרות שהגיעו למחש". The last letter is lost because the row's buffer fills up.
With one-byte letters the whole word fits. This bug is still in FP2.1.

**A defect found and fixed on the way:** the Home screen read catalog words as UTF-8. With one-byte letters they would have shown as `?`.
`m17h_mixed_to_display` handles lines that hold both.

## Stack

Static worst case, free bytes per task. The floors of FP2.1 are kept unchanged for `m17link-fp3-base`.

| Image | start | host | input | radio | ui | audio | dmr | dmrrf | gps | timer | idle | start-up | irq |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| FP2.1 | 676 | 1,228 | 396 | 716 | 640 | 1,620 | 688 | 436 | 988 | 532 | 120 | 1,544 | 1,496 |
| `fp3-base` | 676 | 1,252 | 396 | 716 | 640 | 1,620 | 688 | 436 | 988 | 532 | 120 | 1,544 | 1,496 |
| Combined | 672 | 1,252 | 396 | 712 | 640 | 1,620 | 696 | 436 | 988 | 532 | 120 | 1,544 | 1,496 |

In the combined image nothing calls the IMBE encoder or HD DATA yet, so **their stack use is not in this table**. The prototype's own bench image,
which runs the encoder on the audio task, kept 1,588 B free there as its floor.

## RAM at its peak

| Part | FP2.1 | `fp3-base` | Note |
|---|---|---|---|
| Frame buffer | 34,100 | 34,100 | needed whole: the screen is drawn in RAM |
| RTOS heap (all stacks and queues) | 33,696 | 33,696 | about 26.5 KB fixed, plus 2 KB while FM receives. One old hardware reading: 6,776 B free |
| Audio Test / shared block | 8,192 | 8,192 | shared in FP3 |
| Codec 2 workspace | 7,896 | 7,896 | HD voice decodes and encodes in it, in turns with Codec 2 (3,964 B of 6,320 B) |
| AMBE state | 7,168 | 7,168 | already lent to M17 and to the HD receiver |
| Modem SRAM used (outside main RAM) | 6,144 | 11,200 | of 12,128 |

The heap could give about 2 KB more. It was **not** reduced: the [rule](../memory/STRUCTURAL_OPTIMIZATIONS.md) asks for low-water marks from a radio first.

## The combined image

It exists to measure size and is not a profile. It was built in a scratch copy: FP2.1, `core/m17hd` and overlay 1900 of `b62baa5`, `m17l_hdmin` of
`781f17c`, and a file that only references the encoder and HD DATA so that the linker keeps them. The prototype's rule "HD receive only in an image
without a transmitter" was bypassed **in that copy only**.

| Step on `fp3-base` | Flash | RAM |
|---|---|---|
| + HD voice receiver and IMBE decoder | about +16,850 | +144 |
| + IMBE encoder and HD DATA (short text, position) | about +8,070 | 0: Codec 2's workspace and the shared block |

**Still missing and not measured:** the HD transmit path, HD DATA's connection to the modem, storage and screens, HD settings, and arbitration between them.
They have to fit into 30,280 B of flash and 6,273 B of RAM. **CPU time is not measured either.** Codec and channel decoder timing on the radio decides
whether HD voice works at all, not memory.

## What else was examined

| Topic | Finding | Decision |
|---|---|---|
| Unused code | The linker already removes unreferenced functions. What was left came through the C library | done with SMALL_LIBC |
| Identical functions and tables | 1,785 B in the whole image, in small pieces | not worth the coupling |
| Codec duplicates | Codec 2 3200, 1600 and the MBE code already share the FFT, cosine and logarithm code. About 400 B of small tables are double | leave |
| Channel decoders | HD voice and HD DATA each have a K=7 Viterbi decoder (590 and 464 B) and the same 117 B table; M17's is K=5 | merge when both are integrated, about 0.5 KB |
| Packet buffers | HD DATA needs 5,394 B in three buffers | shared block; no further merge, a received object must survive while the answer is sent |
| UI duplicates | Repeated strings: 3,023 B Hebrew, 1,620 B English | later, needs a change in the generator |
| `-Oz` | the image is identical | no gain |
| `-Os` for the hot DSP files | −188 B | no |
| `-Os` for Codec 2 | −9,424 B | **not adopted**: encoding is already near its 20 ms deadline and must be timed on a radio |
| Link-time optimization | −35,728 B before SMALL_LIBC | **not adopted**: ui falls to 292 B free (floor 608) and gps to 856 (956), and the stack checker loses the path from audio into the codec |

## Optional removals

None is applied. Each row is one switch against FP2.1.

| Removal | Flash | RAM | What the user loses |
|---|---|---|---|
| Extra-large and big fonts | −22,664 | 0 | the large text sizes; Home and calls use the next smaller face |
| Big font only | −7,224 | 0 | the largest text size |
| Audio Test (all) | −16,916 | −9,152 | microphone and codec check on the radio. With the shared block most of the RAM must stay for HD DATA |
| Audio Test buffer 4 KB instead of 8 | 0 | −4,096 | recordings half as long; HD DATA no longer fits the block |
| Device diagnostics | −10,312 | −1,424 | the diagnostics pages used in commissioning |
| GPS satellite view | −6,452 | −168 | the sky plot; position and reports stay |
| Signalling tones | −6,292 | −760 | selective-call tones on FM |
| Fast CPS transfer | −4,200 | −224 | channel files load more slowly |
| Broadcast FM | −3,756 | −48 | FM radio reception |
| DMR emergency | −3,496 | −168 | emergency alarm on DMR. **Safety function: keep** |
| RadioFoundry diagnostics page | −3,292 | 0 | the service page |
| Crash report | −2,108 | −312 | the reason for a crash after a restart. **Keep while hardware is untested** |
| Memory debug commands | −1,152 | 0 | reading memory over the debug link |
| Airband receive | −1,276 | −16 | AM reception |
| DTMF | −1,072 | −8 | DTMF sending and codes |
| Start-up melody | −372 | 0 | the melody |

Codec 2 1600, channel access (CSMA) and DMR could not be switched off alone: other functions of this profile need them, so the build refuses.
DMR's 13.5 KB of RAM are also the memory that M17 and HD voice borrow.

## Recommended FP3 feature matrix

| Function | `fp3-base` | FP3 | Condition |
|---|---|---|---|
| M17 voice 3200, packet SMS, reliable messaging | in | in | none |
| Voice 1600 + data | in | in | time it on a radio; drop it if HD voice replaces it |
| GPS, D1 / DT1 / GWS1 telemetry, roles, gateway | in | in | none |
| Hebrew and English UI, messenger, kept settings | in | in | none |
| DMR, analog FM, emergency, crash report | in | in | none |
| HD voice receive (IMBE decoder) | – | in, experimental | CPU time on a radio; patent review of IMBE ([STATUS](../../STATUS.md)) |
| HD voice transmit (IMBE encoder) | – | separate, after receive | as above, and the transmit path is not written |
| HD DATA text and position | – | in, experimental | shared block; receiving works only while an HD DATA session is open |
| Audio Test | in | in | not at the same time as HD DATA |
| Device diagnostics | in | in for test images | first candidate to drop from a release: 10.3 KB |
| Large fonts, satellite view, broadcast FM, airband | in | in | drop only if the margin is needed, in this order: satellite view, signalling tones, airband, broadcast FM |

**Recommendation:** build FP3 on `m17link-fp3-base` once it has passed the radio checks below. Add HD receive first, then HD DATA, then HD transmit, each with its own stack
floors. No function has to go for the parts that exist today.

## Tests

| Check | Kind | Result |
|---|---|---|
| Small `snprintf` / `strstr` against the host's C library | HOST | 600,010 comparisons, 0 different; also with ASan and UBSan |
| Every Hebrew string, one-byte against two-byte letters: pixels in five fonts, width, cutting, conversion | HOST | 1,981 strings, 0 different; also with ASan and UBSan |
| Same screens in both encodings | SIMULATION | 196 pictures, 195 identical, 1 better (above) |
| Audio Test on the shared block, and the block's ownership | HOST, SYNTHETIC | passed, 1,000 cycles and fuzz, with ASan and UBSan |
| 12 other profiles built at `7261563` and with this change, in separate trees | BUILD | all 12 images byte-identical, FP2.1 is still `3cd0a860…` |
| `m17link-fp3-base` built twice from clean, in two trees, at `a1820d8` | BUILD | identical, `11a66c38…` (the hash changes with the commit) |
| Link checks, warnings, `make stack-check`, stack floors for `m17link-fp3-base` | BUILD | passed; the combined image passes the same floors |
| Offline preflight against Lean's | BUILD | passed, the same network features missing as in Lean and FP2.1 |
| Unsupported `snprintf` conversions in our sources and in every linked RadioFoundry source | HOST | none |
| RadioFoundry host suite with all overlays, UI crawl, M17Link simulator targets | HOST, SIMULATION | passed |
| Unit tests; Python suites `preview`, `memory`, `tools`, Audio Test | HOST | 34 of 34; 174, 34, 150 and 19 passed. 9, 6, 5 and 3 skipped: they need files or tools that are not here |

## Needed on a radio before use

1. `m17link-fp3-base` starts, all menus in both languages, Radio health and link test show right numbers.
2. The moved buffers: settings survive ten restarts; contacts scan during DMR and M17 calls; the debug log stays readable during voice, with each codec
   version in use.
3. Free heap and stack low-water marks (`m17_stack` section) after one hour of use.
4. IMBE and channel decoder times with the prototype's bench image, before any HD integration.

## Repeat it

```sh
firmware/scripts/build_profiles.sh m17link-preview-rc2-fp21 m17link-fp3-base    # sizes and link checks, needs a fresh tree
make -C firmware/_work/pr/tests/host run-m17l-he-compact                         # every Hebrew string
make -C firmware/_work/pr/tests/host HE_COMPACT=1 run-m17l-fp21                  # the simulator with one-byte letters, from clean
tests/audio-selftest/run_all.sh                                                  # Audio Test, shared block included
```
