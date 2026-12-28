<!-- SPDX-License-Identifier: MIT -->
# LRD: the receive-only laboratory image

S7, 2026-12-28. **Nothing was flashed and nobody approved it.** Building an image is not a permission to use it.

## Recommendation

**The isolated image that LRD-S1 builds**, `research/lrd/hardware/firmware-lab` at **`4bd7113a3cecf499ee331fdc9a50fca36aefa838`**: a separate compile-time profile and a reproducible overlay, kept outside `firmware/`. Do not add it to FP3.1's profile list.

| Way | Judgement |
|---|---|
| `m17link-engineering` with a raw recording | **no**: it contains the whole transmitter |
| Dedicated with a hidden switch | no: laboratory code in a product image |
| S7's trial: receive-only `m17link-hd-ref` + the pinned tree's `CONFIG_AIR_RAW` | builds, and shows that the tap exists upstream. But its ring holds 64 ms, so 16-bit recording over 115,200 baud has gaps, and it can still write the data flash |
| **LRD-S1's image** | **yes**: it uses the same tap with a ring of its own, and locks more |
| A copy of the firmware tree | no: a second thing to maintain |

## Review of `4bd7113a` by S7 (BUILD, HOST), from a fresh checkout

| Check | Result |
|---|---|
| Image | 306,352 B flash, 123,400 B RAM; SHA-256 `e2cb75606e07d7d094c3c86f1acf1fa4538b16fd7d5d8d4993f6465216d02dfd`, **the one that LRD-S1 states** |
| `fp3-full`, `dedicated`, `engineering`, `hd-ref`, built before and after the laboratory's files were in the tree | **the same bytes**, all four |
| Its audit | none of 40 transmit, encode, flash-write and write-any-address functions linked; the board's `tx()` is a 4-byte stub; the amplifier's drive is only ever written 0 |
| Does the audit see anything? | yes: run on `fp3-full`, `dedicated` and `hd-ref` it refuses each |
| The switch without its locks, or with raw debug tap, codeplug interface or GPS | does not build |
| Stacks | every task fits, least free 120 B (idle) |
| Upstream's modem and RF chip tests, the tap's (159 checks) and the display mark's | pass |
| Its Python tests | 93 pass, 4 skipped |
| The branch | changes nothing outside `research/lrd/hardware/` |

**Accepted as a laboratory build for a computer.** Not shown by any of this: that the locks hold on a chip, that the cable works above 115,200 baud, that the codec's window is free in a running radio.
The earlier state `06f0e5a2` was checked the same way; it is replaced.

## Compatibility

| With | State | To do |
|---|---|---|
| Release | separate: not in `build_profiles.sh`, not in CI, not in a kit, off by default | keep it so |
| Quick Updater | does not know the image. It has no M17Link host interface, so no GET_INFO, and the start could be confirmed by a person only | S1: refuse it on purpose for now |
| Way back | from this image to FP3.1 needs the same serial loader as any flash. **HW-G2, a fresh backup and a rehearsed way back come first**, as for FP3.1 | owner, S1 |
| Serial lease | owner `diagnostics`, purpose `lrd-lab`; DTR and RTS inactive before it opens | – |
| Studio, Gateway | see a silent device and offer nothing. Not run together | S2, S4: one simulator test each, later |
| Engineering tools | its own command and format (LRD-CAPTURE-V1) | – |

| Finding | State at `4bd7113a` |
|---|---|
| LR-1 the image must name itself | **closed**: `lab=lrd-rx-only` in the version answer, a red bar "LRD LAB - RX ONLY" on every screen. The version stays `56417e3e-dirty` |
| LR-2 owner word of the lease | **closed** |
| LR-3 built on `8daa4ddb`, not on a release | open until there is one. From FP3.1's next candidate on, the firmware sources differ (S8-74); the image has no host stream, but the pin should follow |
| LR-4 continuous 16-bit recording needs more than 115,200 baud | open, HARDWARE. Recordings that fit the ring (5.1 s, or 12.2 s while reading) need no higher rate |

## Before anybody uses it

1. LRD-S3 has reviewed the method and the decision rule, **before** the recording is made.
2. FP3.1's own hardware blockers are settled for that radio: HW-G2, a fresh backup, a rehearsed way back.
3. The owner approves this image, by hash, for one named radio, by cable and attenuator, receive only.
4. Transmitting a test pattern is a **different** image and a different approval.
