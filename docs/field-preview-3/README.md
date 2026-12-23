<!-- SPDX-License-Identifier: MIT -->
# Field Preview 3 RC1: hand-off

2026-12-23. HOST, SIMULATION, SYNTHETIC and BUILD results unless marked as the owner's report. **FP3 has never run on a radio.**
Nothing was flashed, transmitted or published. [Feature matrix](FEATURE_MATRIX.md), [risks](../fp3/RISKS.md).

## The candidate

| | |
|---|---|
| Firmware source commit (frozen) | `5ea1b0df090e7ae4c049b717ee045ec7cbd926d8` |
| Profile | `m17link-fp3-full` |
| Image SHA-256 | `b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be`, 764,152 B |
| Flash / RAM | 84.80 % (1,800 B left under 85 %) / 83.84 % (2,457 B left) |
| Free stack, bytes | start 672, host 1,252, input 396, radio 712, ui 636, audio 1,620, dmr 696, dmrrf 436, gps 988 |
| Receive-only image at the same commit (not pinned) | `c7f3eb4e3cc34b2f5a55a61d1f5380b18bf90f0c578036e986ca5d636e219fcf`, 737,248 B |
| Gateway 0.1.0, host contract revision 4, HDRAW 1 | the same commit |
| Kit revision | `6f5e2dda4500022c030c5379340d3c71dad3b370b14354c3e1e6c3e4179dc566` |
| Pins | `candidate.json` **APPROVED** for installation on **Radio B only**, `release_manifest.json` PINNED |

Two fresh trees give one image. The review and the kit session built the same hash on their own. The earlier reference `220911…` (`0ba6560`) no longer applies:
the commit time is part of the image, and K19 changed the code.

## Results

- [CI on `5ea1b0d`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51409955217): all jobs passed. The Gateway, SDR, data and voice workflows last ran on
  [`a04250e`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51396398854); nothing in their paths changed since.
- [Independent acceptance](https://github.com/Shahar373/DM32-M17-Link/blob/review/fp3-release-readiness/review/fp3/RELEASE_READINESS.md) (`da2cef9`): passed, no P0, no open P1.
- One Gateway test, `test_install_switch_and_roll_back`, fails in the integrator's container, on the validated `6999001` as well. It passes in CI.
- All 32 older profiles and `m17link-fp3-base` are byte-identical to their previous builds.
- Nothing is sent after abort, disarm, disconnect, reconnect, expiry or an unknown outcome. One queued thing is intentional: a text that **Disarm** takes back from the
  Gateway stays queued and goes out when TX is armed again, until it expires. Cancel removes it.

## Not verified on hardware

Everything. In particular: boot and persistence (K18, K19), the modem SRAM (ST-02, [step 1.5](../fp3/TWO_RADIO_PLAN.md#step-15-is-the-modem-sram-left-alone)),
codec and Viterbi timing, the serial cable, RF reception and transmission, and the Raspberry Pi deployment.

## Verdict (the review's)

The review's verdict, given before the approval: installation **conditional** on the owner's approval; receive-only evaluation **go, once installed**; every transmission
conditional, dummy load only, in the order of the review's table. Nothing was verified on air.

## The owner's decisions (2026-12-23)

Typed by the owner and confirmed by them to the integration session.

| | Decision, verbatim |
|---|---|
| IMBE licence | "I have not established the legal position. I knowingly accept that risk and decide to install and use IMBE privately." |
| Transmission | "I have confirmed that I may transmit both standard M17 and this HD emission where I operate. Each goes on air only after its dummy-load tests pass." |
| Installation | "I approve installing source `5ea1b0d`, application SHA-256 `b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be`, on **Radio B only**. Radio A stays on FP2 until B passes acceptance and I approve A separately." |
| Modem memory test (ST-02) | "I approve step 1.5 on Radio B, without transmission." |

**Not approved:** installation on Radio A, and any transmission stage; each needs its own approval. The kit records the approval but **does not enforce "Radio B only"**: do not run its install commands for radio A.

The kit session wrote an automated program for step 1.5 (`tools/fp3-kit/st02`, on `release/fp3-rc1-preparation` @ `f7185cf`). It is not on this branch and not in the pinned kit, and the review
has not judged it. It writes the radio's RAM.

## Next step: build the approved kit

In WSL, inside your clone:

```sh
git fetch origin
git show origin/integration/field-preview-3:tools/fp3-kit/owner_build.sh > ~/owner_build.sh
FP3_REF=integration/field-preview-3 sh ~/owner_build.sh
```

It builds twice, checks the hash, packs the private **approved** kit (`M17Link-FP3-TRX-Kit`, no `UNVERIFIED` in its name) and runs the simulated install and rollback. The build opens no serial port.
The kit is private: do not share it.
Before radio A is ever installed: make a new backup of it (it has run FP2 since the old one).
