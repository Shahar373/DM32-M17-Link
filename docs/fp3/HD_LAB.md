<!-- SPDX-License-Identifier: MIT -->
# FP3 HD integration laboratory

> The complete radio, which also transmits, is [FULL.md](FULL.md). This page describes the receive-only checkpoint, commit `36e44c3`.

**Research only. Never flashed, never on air. Every result here is HOST, SIMULATION or BUILD.** Branch `integration/fp3-hd-lab`, not merged anywhere. The licence and
patent review of IMBE is open, so no image may be given to anybody.

| Read | For |
|---|---|
| [ACCEPTANCE.md](ACCEPTANCE.md) | every feature and how far it is proven |
| [RESOURCES.md](RESOURCES.md) | flash, RAM, stacks, modem SRAM, shared memory, time |
| [TEST_REPORT.md](TEST_REPORT.md) | what was run and its result |
| [RISKS.md](RISKS.md) | known issues and risks |
| [HARDWARE_PLAN.md](HARDWARE_PLAN.md) | two DM-32UV and an RSP1B, supervised |
| [TX_PLAN.md](TX_PLAN.md) | stages for a later, supervised transmitter |
| [MODEM_OFFSET_1000HZ.md](MODEM_OFFSET_1000HZ.md) | the voice loss at ±1000 Hz |

## What was put together

Base: `integration/field-preview-2.1` at `7261563899cfa083bc20056a97940a7654f9b032`, which was not changed.

| Order | Branch | Commit |
|---|---|---|
| 1 | `fix/soft-modem-sync-saturation` | `f3e449e1b61ad4827d8af1adf6b6f2c5a2f400d6` |
| 2 | `claude/focused-gauss-t9loxu` (resources) | `1333b33339035543697c667c50278149bd23b748` |
| 3 | `feature/hd-live-prototype` | `b62baa5699d6003f27263c50cef01532ed0603cf` |
| 4 | `feature/hd-data-prototype` | `781f17c9566fba54f19bcb6839e6f3f30a56cec3` |

**Overlapping changes.** Two inputs corrected the same fault in RadioFoundry's soft modem: a false sync in noise left a wrong frequency offset behind, and the next call could be missed. HD LIVE
cleared the offset only when HD was on and only past a limit; the separate fix does it always. Only the separate fix is in the laboratory (overlay 1703). HD's version is gone, and nothing
measurable was lost with it ([evidence](MODEM_OFFSET_1000HZ.md)). The rest of HD LIVE's overlay is 1900, the resource switches are 2000, and what the integration needed is 2100.

**The voice loss at ±1000 Hz** is real and small, and comes from the same fix. Up to ±800 Hz nothing was found. The fix stays as it is: every variant that avoids the loss by keeping the offset loses whole
packets instead. A better remedy is proposed in the study for a separate change.

**Existing profiles.** The modem fix changes every image that contains the soft modem, by 36 B in FP2.1. That is the only difference. All 32 older profiles built from this branch are **byte
for byte** the images that FP2.1 plus the modem fix gives ([list](data/profile_identity.json)). `m17link-fp3-base` and `m17link-hd-ref` also equal their images from right after the merge. `m17link-hd-rx` and
`m17link-hd-bench` are 8 B smaller, because HD's own receiver was edited here to share its memory with HD DATA.

## Two new profiles

| Profile | What |
|---|---|
| `m17link-fp3-hd-lab-ref` | FP3's base with the transmitter locked. Compare against it |
| `m17link-fp3-hd-lab` | The same plus HD voice, HD DATA, raw frames for a computer, the self-test and the screens |

**The transmitter is locked** (`CONFIG_M17LINK_RF_LOCK`). The state machine refuses, the M17 engine refuses, the board's `tx()` is a stub that returns false, and the modem's transmit start is not
linked. Most of the ordinary transmit code stays in the image so that its size is that of a complete radio. `build_profiles.sh` checks all of this in the linked image and refuses it
otherwise. HD DATA cannot be switched on without either the lock or the complete transmit half (`CONFIG_M17LINK_HD_TX`).

## What the radio does

**M17 menu > HD reception**, in English and Hebrew.

| Choice | Receives |
|---|---|
| Standard M17 | M17 only. The state after every start; the choice is not kept |
| M17 + HD voice | also HD LIVE, IMBE 4400, through the speaker |
| M17 + HD voice and data | also HD DATA |

- Standard M17 works in all three. The signals differ in their sync words, and one receiver tells them apart. While a call is open, another signal does not break in.
- A choice is taken when nothing is being received.
- **Text and position** addressed to this station go to the messenger and to "Stations heard". **Telemetry** is kept only from the chosen Gateway. Each is marked as HD.
- An object may have at most 1,024 bytes on the radio. **Files and voice messages need the computer.** The radio counts and refuses them. Stored voice on the handheld is
  [not enabled](../hd-data/HANDHELD_VOICE_STORAGE.md).
- **No receipt is sent.** The radio prepares none and counts how many it withheld. The sender therefore ends in UNKNOWN.
- **Self-test.** The radio encodes a made-up signal with IMBE, builds HD voice and data frames, receives them from memory, and compares checksums. It never touches the modem. It is refused during a call.
- **For a computer:** KISS port 3 carries the soft bits of every HD frame ([format](../hd-data/RAW_FRAME_INTERFACE.md)). A request to transmit is answered with "disabled in this build".

## Memory the modes share

HD voice and HD DATA use the block that the vocoder lends to an M17 session; IMBE uses Codec 2's memory, because both never play together. HD DATA's receiver and mailbox need one 8 KB block that belongs to
one owner at a time: HD DATA, the Audio Test or the self-test. The later one is refused with a message that names the reason.

## Build and try it

```bash
firmware/scripts/fetch_radiofoundry.sh && firmware/scripts/fetch_toolchain.sh
firmware/scripts/build_profiles.sh m17link-fp3-hd-lab-ref m17link-fp3-hd-lab        # images: research, do not flash
sh research/m17link-hd-voice-data/native/build.sh                                   # the same C code for this computer
python -m pytest -q tests/fp3
python tools/fp3/demo.py --out /tmp/fp3-demo                                        # from the air to the Gateway's session, SIMULATION
make -C firmware/_work/pr/tests/host run-m17l-fp3hd                                 # the screens
```

Two builds of one commit are identical. The commit's time is in the image, so do not commit while building.
