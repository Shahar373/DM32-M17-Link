<!-- SPDX-License-Identifier: MIT -->
# RC2 Field Preview 2 (FP2)

Branch `integration/field-preview-2`: `fix/fp2-firmware-stability` @ `01761cb` with `fix/fp2-modem-stability` @ `808bf1f` merged in,
common base `cffba8a` (C5). For a supervised bench evaluation of one DM-32UV. All evidence is HOST, SIMULATION, SYNTHETIC or BUILD.
**Nothing was flashed, transmitted or measured on a radio.**

| For the operator | |
|---|---|
| [INSTALL_HE](INSTALL_HE.md) · [ROLLBACK_HE](ROLLBACK_HE.md) | preparation, install, way back |
| [ACCEPTANCE_HE](ACCEPTANCE_HE.md) | physical test list |
| [KNOWN_ISSUES](KNOWN_ISSUES.md) · [RELEASE_NOTES_HE](RELEASE_NOTES_HE.md) | limits, changes |

## Integration

- The merge had no conflicts. Every overlay up to 1712 applies in number order to the pinned RadioFoundry `56417e3e`.
- Overlay `1712-m17link-fp2-tests.patch` changes tests only, no firmware source.
- CI: `m17link-preview-rc2-fp2` is now built, preflighted and stack-gated (F-19); `run-m17l-fp2` runs in `messenger-ui`; the new
  `system-integration` job runs all 209 combined-tree tests with their prerequisites; the kit tests also run on Windows.

### The `run-ui` failure

Four scripts of `run-ui` still sent without choosing a recipient, which F-07 no longer allows. They now check the safe
flow: the field reads "Choose", nothing has been sent, Send opens the recipient list, and only a second Send after a choice sends. "Everyone"
is no default anywhere.

## Profile

`m17link-preview-rc2-fp2` is `m17link-rc23-c4` with `CONFIG_M17LINK_DATAONLY=n`, and a test holds it to exactly that. The build fails if
the APL receiver is linked. `BUILD_MANIFEST.json` in the kit records the compiler's effective flags, not the requested ones, and the kit
generator refuses a build whose flags or linker map lack an FP2 capability.

## Build

| | C5 (`rc23-c4`) | FP2 | Limit |
|---|---:|---:|---:|
| Flash | 753,292 B | 753,412 B (83.61 %) | 901,120 B |
| Static RAM | 180,016 B | 178,584 B (84.45 %) | 211,456 B |

Free stack, static analysis (floor in brackets): ui 640 (608), radio 716 (704), host 1,228 (1,196), input 396 (364), audio 1,620 (1,588),
dmr 688 (676), dmrrf 436 (404), gps 988 (956), timer 532 (500), idle 120 (88), start-up 1,544 (1,512), irq 1,496 (1,464).

The image runs from `0x0300C000` to `0x030C3F04`; the codec slot starts at `0x030E8000`. The build stamp holds the commit time, so the
SHA-256 belongs to one commit and stands in the kit's `BUILD_MANIFEST.json`, not here.

## TX inhibit coverage (SIMULATION)

`test_inhibit_every_path` in `m17MessageRadioTest` drives the real radio core with inhibit on. A text, a binary packet (the form of every
handheld ACK, retry, D1 and DT1, and of host KISS packets), PTT, a host stream and the bit error test: none keys. Packets are told why.
`run-m17l-fp2` adds the services: automatic reports and a pending retry with inhibit switched on. `fresh_boot` runs 15 minutes after a
start, with traffic received and a voice call made, and nothing is sent by itself. APL is not in the image.

## Validation of the merged tree

| Suite | Passed | Failed | Skipped |
|---|---:|---:|---|
| C unit tests (`ctest`); the same under ASan and UBSan | 33; 32 | 0 | the OnAir plugin ABI test is left out of the sanitizer run, as in CI |
| RadioFoundry host suite, default target | all | 0 | 0 |
| `run-ui`, and all 22 `run-m17l-*` targets | all | 0 | 0 |
| `run-m17l-fp2` | 27 scenes | 0 | 0; repeated under ASan and UBSan |
| `m17PacketRxTest` (pinned vectors); clean sweep, 19,500 packets | all; none lost | 0 | 0; the vectors repeated under ASan and UBSan |
| Combined-tree system integration (`SI_TREE` = this tree) | 206 | 0 | 2 (older 69 and 74-byte firmware trees are not here), and 1 expected failure, G-5d |
| Gateway against the firmware code, C4B and C5 round trips | 29, 7 | 0 | 0 |
| Messenger flows; stability campaign under sanitizers | 133; 5,000 actions | 0 | 0 |
| Host SDK | 545 | 0 | 0 |
| Preview, home, messenger UI, device diagnostics, firmware validation, audio lab, data voice, Gateway | all | 0 | 1 (a check for Gateways without the 1600 fix) |

## Lab kit

`tools/fp2/make_lab_kit.py` builds `M17Link-FP2-Lab-Kit.zip` from two builds of one clean commit; `tools/fp2/kit/` holds what the operator
runs. The kit contains the application-only image, no codec, no backup and no flashing tool. The zip and the image are private and never
go into the repository or CI artifacts (the c2fx table licence is open).

`tests/preview/test_fp2_lab_kit.py` checks refusals (other images, changed files, another commit, a capability off, a damaged backup) and
runs install, interruption, resume and rollback on RadioFoundry's simulated radio. A pass of the codec and stock checks needs the owner's
real NRF-049 files, so it can only be shown on the owner's PC.

```bash
python tools/fp2/make_lab_kit.py --build1 <a>/build/m17link-m17link-preview-rc2-fp2 --build2 <b>/build/m17link-m17link-preview-rc2-fp2 \
  --lean-dir <a>/build/m17link-m17link-lean --stack1 stack.txt --build-log build.log --rf-repo <a> --out <outside the repository>.zip
```

## Findings F-01 to F-19

| Id | State in FP2 |
|---|---|
| F-01, F-04 | Fixed in source; the APL receiver they concern is not in this image |
| F-02, F-03, F-06 to F-12, F-14, F-15 | Fixed; HOST and SIMULATION evidence |
| F-05 | Fixed (overlay 1702); pinned vectors and a reduced clean sweep pass on the merged tree |
| F-13 | Fixed in SIMULATION; hardware test C6 decides |
| F-16 | Kit, checks and rehearsal done; the install itself is hardware only |
| F-17 | Deferred (known issue) |
| F-18 | Kept on purpose: receipts are Off by default |
| F-19 | Fixed: the FP2 profile is in the CI build, preflight and stack gate |

Details: [firmware fixes](../rc2-3/FP2_FIRMWARE_FIXES.md), [modem review](../rc2-3/FP2_MODEM_REVIEW.md).
