<!-- SPDX-License-Identifier: MIT -->
# FP3 HD laboratory: consolidated test report

23 December 2026, one Linux computer with 4 cores. Firmware images: commit `9c23021cc39a710658c6d6439fe0faeef75066d9`; later commits change tests and documents only.
**Nothing here ran on a radio, a Raspberry Pi or a real SDR.** These are CI's commands, run by hand. This page is about the receive-only laboratory; the complete radio's tests are in [FULL.md](FULL.md).

## Result

Every suite run by hand passes. GitHub's own CI on `36e44c3` had **three red jobs** out of five workflows, listed below. Four things to know:

- One existing test failed once and is not stable (`test_s23_no_internet_store_and_forward`, below).
- The conformance job was **not run**: its submodule from another repository was not fetched. The core library it tests is unchanged here.
- Raspberry Pi jobs and the long campaigns were **not run**.
- CI: `datavoice`, `sdr-modem` and `hddata` green. Red: `windows-msvc` (a host test used `%z` with a type that is too short on Windows; corrected later, the radio's code was right), `messenger-ui`
  (the job ran `tests/fp3` without building the core library; corrected later), and the Gateway's `browser` job (a test counts an IMBE transfer that cannot happen where IMBE is not installed; the Gateway session owns it).

## Firmware (BUILD)

| Check | Result |
|---|---|
| All overlays apply once, in order, on the pinned RadioFoundry | yes |
| **Reproducible:** both laboratory profiles built twice from one commit, in different folders | identical. `m17link-fp3-hd-lab` `c05a104afdea…`, `-ref` `91eaae06368e…` |
| 32 older profiles against FP2.1 with the modem fix only | **32 identical** ([list](data/profile_identity.json)) |
| Flash and RAM under 85 % | yes: 81.79 % and 82.11 % ([RESOURCES](RESOURCES.md)) |
| Transmitter lock, HD parts, cold buffers, shared block in the linked image | OK |
| Static stack check and stack gate, both profiles | every task fits, both pass |
| Modem SRAM: place, alignment, users | 11 buffers, 0 problems |
| Only known `snprintf` conversions in the laboratory's linked sources | yes |

The full checksums change with every commit, because the commit's time is in the image.

## Suites (HOST and SIMULATION)

| Suite | Result |
|---|---|
| Core library, `ctest` | 36 of 36; under ASan and UBSan 35 of 35 |
| RadioFoundry's host tests with all overlays, including M17 and DMR regressions | pass |
| RadioFoundry's screen flows; M17Link's in English and Hebrew, HD pages included | pass |
| M17 packet receiver regression | pass |
| Messenger flows; stability campaign, 5,000 actions under ASan and UBSan | 133 pass; 0 failed |
| **`tests/fp3`**: the laboratory's receive chain, and firmware to computer end to end | 56 |
| **HD LIVE** golden vectors and research tests | 195 |
| **HD DATA** golden vectors, malformed input, recovery, receive-only session | 300 |
| SDR: `tests/sdr`; package | 165 (1 skipped); 424 (5 skipped, 4 of them run below) |
| SDR with the real Gateway | 71 |
| Vehicle Gateway: unit; integration | 554; 292 (1 skipped) |
| Vehicle Gateway in a browser, desktop and phone, English and Hebrew | 50 |
| Firmware's own C code against the Gateway (RC2.3) | 4 and 7 |
| Web application: type check and build | pass |
| Studio, SDK, tools, integration | 867 (4 skipped) |
| Gateway, Home Station, Station Map | 105, 145, 175 |
| System scenarios | 50, twice |
| System integration, with CI's guard | 206 |
| Profile and Hebrew text tests: preview, Home E.3, messenger | 190, 29, 2 |
| Audio laboratory | 242 |
| Storage, device diagnostics, memory, data and voice, firmware validation | pass |
| Links, file names, workflow syntax, generated reports | pass |

Remaining skips need Windows, or evidence of older builds, or cover a case that no longer applies.

## Found and corrected on the way

| Found by | What |
|---|---|
| comparing images | HD's menu row and Hebrew texts had changed older images by up to 100 B. Now only where HD is built |
| profile tests | two suites keep closed lists of profiles and did not know the new ones. Added, with a new test that fixes exactly which switches they have |
| review of documents | the modem fix was described wrongly in [HD_LAB](HD_LAB.md) |

**The unstable test.** `test_s23_no_internet_store_and_forward` waits until the Gateway notices that Telegram is away and then reads the first queued message. The first can happen before the second. It failed once
on a loaded computer and passed three times alone; two full repeats passed afterwards. The test and the code it covers were not changed here.

## Radio sweeps (SIMULATION, SYNTHETIC)

C/N0 in dB-Hz. White noise, no fading, an assumed channel filter.

HD DATA through the firmware's own receiver, share of frames right ([data](data/hd_data_firmware.json), 12 bursts of 88 frames a point):

| Rate | 45 | 46 | 47 | 48 | 50 | 52 |
|---|---:|---:|---:|---:|---:|---:|
| 1 (18 bytes a frame) | .31 | .67 | .89 | .996 | .999 | 1 |
| 2 (26) | .21 | .47 | .81 | .91 | .995 | 1 |
| 3 (34) | .04 | .33 | .66 | .95 | .99 | 1 |

Rate 2 at 55 dB-Hz off frequency: at least .994 up to ±1000 Hz, .83 at −1200 Hz and .91 at +1200 Hz.

| Question | Answer |
|---|---|
| Standard M17 at ±1000 Hz | a small loss from the modem fix, confirmed and explained ([study](MODEM_OFFSET_1000HZ.md)) |
| HD without its own modem workaround | no measurable loss, 9,600 transmissions of each kind |
| False sync: SDR, 360 s of noise and 105 s of M17 | no HD event |
| False sync: soft modem, 0.4 h of noise | no false frame or packet; 2,038 chance syncs instead of 6,312 before the fix |
| Wrong HD DATA frame accepted by the SDR, 43,200 sent | none |

## Demonstration (SIMULATION)

`python tools/fp3/demo.py`: made-up IQ goes into the firmware's own C receiver, over a simulated serial line into the Gateway's session, and into the SDR receiver. One M17 packet, one HD call through the speaker, and
**7 of 7 objects byte for byte**: Hebrew and English text, position, telemetry, IMBE and Opus voice, and a file finished in a second transmission. 8 answers were withheld
([result](data/demo/demo.json)). Run twice with the same result.
