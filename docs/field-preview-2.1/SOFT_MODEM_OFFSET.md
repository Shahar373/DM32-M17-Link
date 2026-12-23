<!-- SPDX-License-Identifier: MIT -->
# Soft modem: calls lost after a false sync

Branch `fix/soft-modem-sync-saturation`, from `integration/field-preview-2.1` at `7261563`. Fix: overlay
`1703-m17link-modem-offset.patch`. Everything here is HOST, SYNTHETIC or BUILD. **No radio was flashed or keyed, and nothing below has
been verified on hardware.**

## The defect

On an open channel the soft modem (`core/air/air_softmodem.c`) now and then takes noise for a sync word.

1. `commit()` scales a sync that came in at a low level up to the nominal one, up to four times, and its offset with it. The result can be
   several times `OFF_MAX`, the most the search itself accepts.
2. When no further sync comes, the lock ends and the average of the input takes over again. The offset stayed.
3. The gates for M17's sync words look at signs. With the line far off its middle they see one sign only, so the next call's sync is never
   tried. That lasts until the signal's level steps or another sync happens to fit.

In noise the offset was out of its limits 46 % of the time. A packet has one LSF sync to be found by, so it was lost whole. A voice
call has a sync every 40 ms and nearly always recovered.

It was found while working on another mode; standard M17 has it alone, as shown here.

## The fix

When the lock ends, the offset and the baseline are cleared and the sign history is rebuilt (`unlock()`, called at both places where the lock
ended). There is no switch: every image with M17, P25 or NXDN reception gets it. Nothing on the air changes.

| Variant tried | Packets lost of 8,000, strong or 300 Hz off | P25 on a slope tap: calls with all units |
|---|---:|---:|
| Unpatched | 60 | 289 of 500 |
| Clear only an offset past `OFF_MAX` (the first form of the fix) | 19 | 285 |
| **Clear at every unlock (chosen)** | **7** | **288** |
| The same, and refuse low syncs with a large offset | 6 | 209 to 212 |

The last one would have been a regression for boards with a slope tap (D578UV), where a real first sync looks like that.

## Before and after, standard M17

`python tools/modem/sweep.py --full`: the firmware's encoder, 4FSK at 48 kHz with noise and tuning error, a channel filter, a
discriminator, then the firmware's modem, framer and receiver at 8 kHz. 49 cases with 40 seeds each (1000 to 1039), the same samples for both.
Per case: [data](data/soft_modem_offset_sweep.json).

| Case | Sent | Lost whole, before | after | Received right, before | after |
|---|---:|---:|---:|---:|---:|
| Packets, strong (noise, carrier or FM voice in between) | 18,000 | 70 | **1** | 99.61 % | 99.99 % |
| Packets, 300 to 1,000 Hz off, 52 dB-Hz | 12,000 | 88 | **52** | 99.27 % | 99.57 % |
| Packets, weak, 44 to 50 dB-Hz | 10,000 | 5,695 | 5,676 | 43.05 % | 43.24 % |
| Voice, strong | 9,000 | 0 | 0 | 100.00 % | 100.00 % |
| Voice, 300 to 1,000 Hz off, 52 dB-Hz | 6,000 | 0 | 0 | 99.99 % | 99.98 % |
| Voice, weak, 44 to 50 dB-Hz | 5,000 | 45 | **31** | 68.91 % | 69.17 % |
| Voice, 300 ms of the call gone | 6,000 | 0 | 0 | 66.41 % | 66.53 % |

- Packets are counted whole, voice in frames. No packet arrived with a wrong payload, before or after.
- No signal, 3.9 hours each: no false voice frame or packet in either. False syncs fell from 202,246 to 17,526, the offset was out of its limits
  0.6 % of the time instead of 46 %.
- Weak voice frames accepted with bit errors: 10,675 before, 10,817 after, of 125,000; more frames arrive.

### One small cost

At 1,000 Hz off, a kept offset helped when the next call was off by the same amount. Fresh seeds, 52 dB-Hz: of 200,000 voice frames 128 were
missing before and 203 after, and 6 against 36 came with a wrong payload; mostly early in the call. At the same tuning error, 115 of 8,000 packets were lost before
and 73 after. Up to 600 Hz off there is no difference in voice.

The reason given here is not the main one: see [MODEM_OFFSET_1000HZ](../fp3/MODEM_OFFSET_1000HZ.md).

### What remains

A chance sync still holds the modem for up to about 90 ms, so a call that starts in that time can still lose its first sync.

## Regression tests

`m17ModemOffsetTest` (in overlay 1703, run by CI with RadioFoundry's host tests): each of M17's sync words once, faint and far off, then noise,
then a strong packet; 500 packets after random noise; real packets at four levels and five offsets.

| | Unpatched modem | Fixed |
|---|---|---|
| Checks failed of 690 | 9 | 0 |
| Packet lost after one crafted faint sync | sync 4, both signs | none |
| Strong packets lost after noise, of 500 | 10 | 0 |

It passes under ASan and UBSan. The whole overlay host suite passes. P25 and NXDN, 30 further noise seeds on slope taps: the same syncs, and symbol errors that differ
by a few either way (12,906 against 12,833 at most); 1,000 P25 calls: 552 complete before, 550 after.

## Resources (BUILD_VERIFIED)

All 32 profiles of `build_profiles.sh`, built with and without the overlay from the same commit, no warnings:

- **Flash +36 B and RAM 0 B in every profile.** The `dmr` task has 16 B more stack free; no other task changes. Every task fits.
- FP2.1: 759,720 B flash (84.3 %) and 179,152 B RAM (84.7 %), under the planning limit of 85 %.
- Fullest image, `m17-full-exp`: 867,940 B (96.3 %).
- Receive work in noise falls: about a quarter fewer sync searches a block. Counted on a host, not timed on a radio.

An installed FP2.1 kit does not contain this fix. Building one changes the image and its SHA-256, so the kit has to be made again.

## Not verified

The receiver of a real DM-32UV: its channel filter and the 8 kHz copy are modeled from assumptions, so the rates above say which is better, not how
often a radio loses a call. A bench check would be: an open channel, a strong packet every few seconds, a few hundred packets, before and after.
