<!-- SPDX-License-Identifier: MIT -->
# LRD: the receive-only laboratory image

S7, 2026-12-28. **Nothing was flashed and nobody approved it.** Building an image is not a permission to use it.

## Recommendation

**The isolated image that LRD-S1 already builds** (`research/lrd/hardware/firmware-lab`, commit `06f0e5a2`): a separate compile-time profile and a reproducible overlay, kept outside `firmware/`. Do not add it to FP3.1's profile list.

| Way | Judgement |
|---|---|
| `m17link-engineering` with a raw recording | **no**: it contains the whole transmitter |
| Dedicated with a hidden switch | no: laboratory code in a product image |
| S7's trial: receive-only `m17link-hd-ref` + the pinned tree's `CONFIG_AIR_RAW` | works as a build (555,044 / 164,576 B; `tx()` a stub), and shows that the tap exists upstream. But its ring holds 64 ms, so 16-bit recording over 115,200 baud has gaps, and it can still write the data flash |
| **LRD-S1's image** | **yes**: it uses the same tap with a ring of its own, and locks more |
| A copy of the firmware tree | no: a second thing to maintain |

## What S7 reproduced (BUILD, HOST), from a fresh checkout

| Check | Result |
|---|---|
| Image | 307,340 B flash, 123,344 B RAM; SHA-256 `01f2343b5070b83ee645737ad25f0db4f96244c0ee8be4ef4cb5d0e4f0805257` |
| FP3.1's `dedicated` and `fp3-full`, built before and after the laboratory's files were in the tree | **the same bytes** |
| Its audit | none of 37 transmit, encode and flash-write functions linked; the board's `tx()` is a 4-byte stub; the amplifier's drive is only ever written 0 |
| Stacks | every task fits, least free 120 B (idle) |
| Upstream's modem and RF chip tests, its own tap test | pass |
| Its host and capture tests | 82 pass |
| The branch | changes nothing outside `research/lrd/hardware/` |

It cannot answer, retune, or store by itself; amplifier pins, the RF chip's transmit state and data flash writes are refused at the lowest function and counted. It can switch the frequency correction off for a measurement and puts it back.
The ring uses the codec window, which this image does not load: no lesson for the dedicated profile's budget.

## Compatibility

| With | State | To do |
|---|---|---|
| Release | separate: not in `build_profiles.sh`, not in CI, not in a kit, off by default | keep it so; a test that the release's list does not contain it, when FP3.1 is released |
| Quick Updater | does not know the image. It has no M17Link host interface, so no GET_INFO: a manifest would need `get_info: false`, and the start could be confirmed by a person only | S1: refuse it on purpose for now |
| Way back | from this image to FP3.1 needs the same serial loader as any flash. **HW-G2, a fresh backup and a rehearsed way back come first**, as for FP3.1 | owner, S1 |
| Firmware identity | reports `56417e3e-dirty`, which any local build may report. Nothing on the display says "laboratory" | LRD-S1: LR-1 below |
| Serial lease | the capture tool takes the project's port lock and holds DTR and RTS inactive before it opens | owner name `lrd-lab`; C3's word is `diagnostics` (LR-2) |
| Studio, Gateway | see a silent device and offer nothing. Not run together | S2, S4: one simulator test each, later |
| Engineering tools | its own command and format (LRD-CAPTURE-V1); nothing of S6's laboratory pages is reused or changed | – |

**Findings for LRD-S1, none blocks the research:**
**LR-1** the image must name itself, in its version answer and on the display, so that nobody takes it for a normal radio.
**LR-2** lease owner `diagnostics`, with `lrd-lab` as the purpose.
**LR-3** the build is pinned to `8daa4ddb`; the firmware sources at `b02e0c50` are the same. Pin it to the FP3.1 release once there is one.
**LR-4** continuous 16-bit recording needs a baud rate above 115,200 on a cable whose data line is also the PTT line (R17). Begin with recordings that fit the ring.

## Before anybody uses it

1. LRD-S3 has reviewed the method and the decision rule, **before** the recording is made.
2. FP3.1's own hardware blockers are settled for that radio: HW-G2, a fresh backup, a rehearsed way back.
3. The owner approves this image, by hash, for one named radio, by cable and attenuator, receive only.
4. Transmitting a test pattern is a **different** image and a different approval.
