<!-- SPDX-License-Identifier: MIT -->
# Where the samples are taken

**Tap point:** the HR_C7000's FM receive memory, 8 kHz, signed 16 bit, two halves of 256, read by the CPU in the interrupt that says a half is full. It is the first place in the radio where software can see the discriminator, and the same place FP3.1's M17 and HD receivers start from. Source: `hrc7000_air.c` `take_half`, `hrc7000.c` `hrc7000_fm_rx_audio`.

## Before the tap: cannot be bypassed

| | Operation | Known |
|---|---|---|
| 1 | FD6818: LNA, mixer, IF filter, AGC, converter | gain registers are read out with each capture |
| 2 | FD6818: channel filter, 0x43 | the word is read; its true width is not known |
| 3 | FD6818: AFC, 0x73 | bit 4 read, and settable for one capture; whether it acts on slow tones is **unknown** |
| 4 | FD6818: discriminator | whether it saturates on clicks is **unknown** |
| 5 | Analog output, board, SoC converter | a capacitor on this path is possible: **unknown** |
| 6 | HR_C7000: low-pass near 3 kHz | upstream bench, one radio |

## Bypassed by the laboratory capture

| | FP3.1's receiver does this next | In the capture |
|---|---|---|
| | FD6818 high-pass 300 Hz, de-emphasis, 3 kHz low-pass | off (0x2B); as for M17, set by the driver, not by the laboratory |
| | HR_C7000 band-pass | off (`FM_BANDWIDTH` 0); same |
| | ring of 512 samples, dropped when the modem task is late | not used: the half goes straight into the capture's ring |
| | DC removal, matched filter, slicing, any gain | not used |

The one transformation is the byte order: the modem's memory is big-endian, the capture is not. No gain, offset, filter, limit, average or decimation. A host test drives the real driver on simulated registers and compares every sample (159 checks).

## What tells about lost samples

| Event | Seen by | In the capture file |
|---|---|---|
| ring full, reader too slow | the ring counts each half | gap of exact size, `overrun` |
| an interrupt never ran | time since the last half, and the half's number (they alternate) | gap of exact size, `overrun` |
| the chip's copy stopped and was set up again | the driver's 200 ms watchdog | gap of unknown size, `source_restart` |
| the receiver was tuned by hand | the board's receive function | gap of unknown size, `source_restart` |
| the chip names neither half, or moved on during the copy | its half register, read before and after | gap of unknown size, `unknown` |
| a frame damaged on the cable | CRC-16 | **no gap**: the block is asked for again |

Block numbers are 32 bit and count lost halves too; each block has a microsecond time. A half delayed by up to 47 ms is still counted right.

## Limits

* The radio must be on a DMR channel (the tap is part of the digital receiver). The tool sets the VFO to DMR on the wanted frequency; the setting is not stored. A change of channel or frequency during a capture is a `source_restart`, and the file then names no frequency.
* Full scale is near ±5.6 kHz at 5.7 to 6 counts per Hz. The tool counts the samples at both limits. Such a sample is clipped, not wrong elsewhere. **Clean limits do not prove a clean discriminator**: the low-pass comes after it.
* Set-ups A and B may have opposite sign (`RF_MODE` bit 4 differs). The capture says `polarity: null` until measured.
* None of this has run on a radio.
