<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Session 3 (firmware)

- **Branch:** `feature/fp31-firmware-experience`, from `d3c3c176`. No PR was opened.
- **Enabling commit:** `6ddb12e0b774596c2c88b85584265b12bcb61ee4`. Not `3fb91aaa`, which does not compile inside the firmware.
- **HARDWARE evidence: none.** Nothing was flashed, transmitted or written. No image is approved for a radio.

## Commits

| Phase | Commit |
|---|---|
| B optimization | `55b3ba4b` |
| C Hebrew menus | `138dc3f9` |
| D automatic role | `d4f40c13`, `eff4e886`, `a414c5fe` |
| Role tests in a whole radio | `e700aa73` |
| CPS audit and reader | `711f7863`, `94806081` |
| S3-1, two profiles that did not build | `910c6d51` |
| Write gate, prototype profile only | `c1992160` |
| Staged writes in simulation | `88c20194` |

## Images (BUILD, two clean trees each, byte-identical, sources at `a414c5fe`)

| Image | SHA-256 | Flash | RAM | UI stack |
|---|---|---:|---:|---:|
| Installed FP3 Full, rebuilt from `5ea1b0d` | `b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be` | 764,152 | 177,280 | 636 |
| Engineering | `531290bb28cb3b113354bdcc234df97cfbf85b118651d44fd5d2551896687117` | 713,576 | 172,192 | 1,148 |
| Dedicated | `9b97546b838e221ddc8f13474a07d3f5fb875de34bda084692b208f68038f940` | 688,536 | 170,696 | 1,148 |

From `88c20194`, two clean trees each, byte-identical (BUILD). The sizes of the first three did not change; the hashes did, because an image carries
its commit's time:

| Image | SHA-256 | Flash | RAM | UI stack |
|---|---|---:|---:|---:|
| FP3 Full | `97d31f91078a0d3029b94b201e1274af037f9bfa14c056d2e721ca99aa24b617` | 764,152 | 177,280 | 636 |
| Engineering | `a67e80848ec2a3c7429115f67fb0cd5fd9305efa1c9e580d297a7cb159e5e6d8` | 713,576 | 172,192 | 1,148 |
| Dedicated | `e7317bb1cbf2ddd12cbd80a2213196db395b6ea556fc9316ff9543bb6777987a` | 688,536 | 170,696 | 1,148 |
| **Prototype** `m17link-dedicated-gate`, never for a radio | `f192d1ea827a67bc483d8635c17aa3d08708f56c19600e812556903b390ac803` | 691,000 | 170,736 | 1,148 |

These builds are older than the section on S7's review below, which has the current sizes.

The rebuilt FP3 Full is the installed image, byte for byte. Its profile gives the same bytes from this branch's sources when the time stamp is equal.
**Not so from `c1992160` to `2c86e3cd`:** there the write gate's overlay moved 146 bytes in it, with the gate off. S7 found it (B1); the sizes did not show it. The FP3 Full
hash in the second table is such an image: do not use it.
These images contain no codec, as before.

## After S7's review of `910c6d51`

| Finding | Change |
|---|---|
| S3-2 | "PTT held" could stay on after a key injected over the cable. The PTT key is now read from the radio's own scan, so an injected PTT can neither hide a real press nor keep it held ([ROLE](ROLE.md)) |
| found with it | The operator's OK to a computer's request to transmit no longer counts if something was injected since the question, or in the 10 s before |
| S3-4 | The reference reader reports a short READ answer as `ReadError` |
| S3-5 | This file's sentence on `radio_m17.c` |
| check | `tools/fwmatrix/frozen_images.sh`: the 39 images outside FP3.1's two are compared byte for byte, in the firmware workflow too |

Cost (BUILD): Dedicated 688,536 / 170,696 to **688,756 / 170,712** and Engineering 713,576 / 172,192 to **713,796 / 172,200** bytes of flash / RAM, +220 / +16 and
+220 / +8. Stack margins: input 392 to 396, no other changed. The other 39 images have the bytes of `910c6d51`; FP3 Full at the fixed time is `51ced300…8d80`.

The write gate's own findings, in the commit after the merge of these ([WRITE_GATE](WRITE_GATE.md)):

| Finding | Change |
|---|---|
| B1 | every line of overlay 3400 is behind its switch. All 41 other images have the same bytes with and without it |
| F1 | a program that drives the menus with injected keys needs the window too. One place, `storage_job_post`, asks for every menu store |
| F2 | a block that the flash refused makes the session "cut off", never "completed" or "nothing written" |
| F3 | a session's result counts only its own writes; a stock session closed with a sector pending is "cut off". Any number of single settings may go in through one window: kept, and now written down |
| F4 | nothing may have been injected in the 10 s before the page came up either |
| F5 | the host goes silent after every request before COMMIT: tested |

Prototype: 691,344 / 170,744, +2,588 / +32 against Dedicated, all stack margins the same. With S3-3 and S3-6 merged: 691,508 / 170,768, +2,568 / +32.

## Receipts after a local PTT, and Standalone (S3-3, S3-6)

The coordinator's approval for both came through S7. Details, the condition table and who answers when: [ROLE](ROLE.md).

- After the operator's PTT the radio answers standard messages itself; the computer is refused until a new attach. A computer that takes over ends the
  radio's own waiting receipt. A receipt is sent within 18 s of the message or not at all, and no longer inside a later voice call.
- Standalone says "עצמאי עד להפעלה מחדש", or "עצמאי זמני" beside a value. It is not written to the settings.
- Cost (BUILD): Dedicated 688,940 / 170,736 (+184 / +24), Engineering 713,976 / 172,224 (+180 / +24). No stack margin changed. The other 39 images keep
  their bytes.
- **Open decision:** between a new attach and the operator's yes nobody answers. The computer owns the receipts and may not send. Letting the radio
  answer until the computer is allowed to send would close it. That changes FP3's rule for the program, so it waits for S7 and S2.

## After the independent review (Session 8)

| Finding | Result |
|---|---|
| S8-01 | A computer's call that ends because its data stopped now ends the attach and the permission, as a local PTT does. HD LIVE and the M17 stream. No faster PTT, and **not** for a packet, an HD DATA burst or after the last frame ([ROLE](ROLE.md)). In S8's `test_break_in.py`, unedited, the row `seen=False` changes from Gateway, armed, 1 transmission to Handheld, not armed, 0; `seen=True` stays |
| S8-03 | A test that an attach drops an older permission, with Gateway chosen by hand |
| S8-09 | Not closed in the firmware. A program that is quiet and one that starts with exactly the next number look the same; to refuse the number after 4 s of silence would also take the permission from every honest program that pauses. [HOST_CONTRACT](../../fp3/HOST_CONTRACT.md) now gives the true times, a test holds them. TX_DISARM on opening closes it |
| S8-14 | [CPS_AUDIT](CPS_AUDIT.md) now says that the host's backup is not a way back today: it has no secrets. The correction in the program is S2's |
| S8-16 | The damaged M17 tag: the error was in this session's reference reader (`tools/fp3/radio_config.py`), from which S2's was made. Corrected, and compared with the firmware over 43,520 damaged and whole tags. S2's copy is S2's |
| S8-74 | A computer's M17 stream that went out whole is reported as sent, in FP3 Full, Dedicated and Engineering, by the owner's decision of 2026-12-28. FP3 Full is no longer the installed program: the way back is the installed file ([STREAM_END](STREAM_END.md)) |
| S8-05 | Note only: ST-02's ranges can be derived for `m17link-engineering` from its ELF symbols `__codec_tab_hi`, `__modem_bss_lo`, `__modem_bss_end` and `__modem_bss_hi`. They are the same as in FP3 Full, and so is the sector buffer. The image has debug memory writes and the HD self-test. ST-02 would also need this image's size and hash, and a new review |

Cost (BUILD): Dedicated 689,036 / 170,736 (+96 / 0), Engineering 714,072 / 172,232 (+96 / +8), gate prototype 691,604 / 170,768 (+96 / 0) bytes of flash / RAM. No stack
margin changed. The other 39 images keep their bytes.

## Done

| What | Evidence | Document |
|---|---|---|
| Baseline, resource reports, host contract | BUILD, HOST | [ENABLING](ENABLING.md) |
| Two smaller profiles | BUILD | [OPTIMIZATION](OPTIMIZATION.md) |
| Four-entry Hebrew menu, status rows, screens | SIMULATION | [UX](UX.md) |
| Automatic, Standalone, Gateway | HOST, SIMULATION | [ROLE](ROLE.md) |
| CPS audit, read-only reference reader | SOURCE, HOST | [CPS_AUDIT](CPS_AUDIT.md) |
| Every profile builds again, with a test for each | BUILD, HOST | [S3-1](S3-1.md) |
| Write gate with a Hebrew page, prototype | HOST, SIMULATION, BUILD | [WRITE_GATE](WRITE_GATE.md) |
| Failure matrix of staged writes, five gaps | SIMULATION | [STAGING](STAGING.md) |

## Not done, or not reached

- **The 8 KB RAM target:** 6,584 bytes were recovered. More needs measured heap and stack use from a radio.
- **Link-time optimization:** rejected. Its image fails the HI/LO safety check.
- **PTT does not stop a computer's transmission at once.** The key garbles the data on the shared pin and the call
  ends 870 to 1,110 ms later for lack of it (S7's simulation, `docs/fp31/PTT_TIMING.md`; the 0.7 s given before was too low). A key held through that
  end may have to be released and pressed again (S3-7, note in [ROLE](ROLE.md)). While nothing is being sent, local PTT comes first.
- **"Standalone" is not kept over a restart.** The radio returns to Automatic, and the screen says so. Gateway is kept.
- After the cable is pulled, a packet already permitted can still go out if the channel was busy, within 5 s.
- The input task's stack margin is 4 bytes lower than FP3's (392; floor 364).
- **The write gate is in no production image.** Every other image still accepts codeplug writes over the cable.
- **Staged writes are not atomic** in every case, and no image has them.
- The discovery record and Hebrew channel names are not in the firmware.

## Tests (one pytest process per folder)

| Suite | Result |
|---|---|
| C core (`ctest`) | 38 passed |
| `tests/fp31_firmware` (role, all profiles, Hebrew, CPS, gate, staging) | 225 passed, 1 skipped (S2's reader is not in this tree; with it, passed) |
| Role rules under memory checkers, 200,000 random steps, power cuts | 1,159 checks, 0 failures |
| `tests/fp3` on FP3 Full, two simulated radios | 230 passed, 2 skipped (role tests; codec library not built) |
| `tests/fp3` on the dedicated and on the prototype's code | 251 passed, 1 skipped, each |
| All 42 profiles compiled and checked from a clean tree | 42 of 42 |
| Power lost at each of 36,954 flash operations of a staged write | all old or all new |
| Simulator targets `run-m17l*` | 27 of 27 |
| Every Hebrew screen, radio geometry | 259 screens, 0 remarks |
| `tests/gateway`; `gateway/tests` unit and integration; `tests/system` | 105 passed; 1,005 passed, 1 skipped (at `94806081`; `gateway/` and `host/` are unchanged since); 50 passed |
| `tests/sdk` | 549 passed, 4 skipped |
| `tests/hddata` | 310 passed, 2 skipped, **1 failed** |
| `tests/preview/test_preview_profile.py` | 75 passed, **13 failed** |
| `tests/audio-lab/test_phase22c_atest.py` | 7 passed, 14 skipped, **1 failed** |
| `tests/fp3_kit`, `tests/firmware_validation`, `tests/device_diagnostics`, `tests/fp31` | 156, 34, 83, 30 passed |
| Ownership checker | 0 files outside S3 |

**IMBE:** no codec or audio file was changed, and FP3 Full builds to the same bytes. The role work reads the PTT key in the input task; in
`radio_m17.c` only a compile-time size check changed. The codec itself was not run here, so voice quality on
the new images is not verified.

Known failures: **15**, all lists owned by S7 that name the allowed profiles. [Request 001](requests/001-profile-allowlists.md) has the patch;
with it they pass.

## Contracts and requests

- Added, and additive: KISS operations `0x0B`–`0x0E`, refusal 13, three capability bits. Installed FP3 radios and old hosts keep working (HOST).
- [Request 001](requests/001-profile-allowlists.md) to S7: the closed lists.
- [Request 002](requests/002-cps-interface.md) to S2 and S7: the CPS interface, and the decision about unguarded writes, since made: a gate.
- [Request 003](requests/003-write-gate-and-reader.md) to S2 and S7: answers on the reader, **two secrets its backup still keeps**, staging gaps.
- [Request 004](requests/004-stream-end-allowlist.md) to S7: one closed list names the switch of S8-74. One preview test fails until then.
- Hot files: `firmware/scripts/build_profiles.sh`, `firmware/scripts/sync_tree.sh`, `host/sdk/python/m17link/kiss.py`.
- **The repository's preflight refuses both new images**, because they leave out broadcast FM, which it lists as required. It was not changed.
  `tools/fp3/check_fp31_preflight.py` accepts that one missing feature and nothing else. S7 has to agree to this before an image is a candidate.

## Hardware checks before anything here counts as validated

In this order, each started by the operator, after the plans in [HARDWARE_ACCEPTANCE](../HARDWARE_ACCEPTANCE.md):

1. **Look at the installed radio's Home screen.** By the source it shows RadioFoundry's Home and not E.3, because the DM-32UV draws 220 pixels wide
   and E.3 needs 240. This branch keeps that Home and adds four rows.
2. **CPS-H1 to H3**: read only, with the firmware already installed ([list](CPS_AUDIT.md#9-needed-on-hardware-in-this-order)).
3. **ST-02** on both radios, before any write.
4. The engineering image on one radio: start, recovery, calibration values unchanged, IMBE voice against the FP3 radio, both ways.
5. **HW-R1 to HW-R7**, role and PTT ([list](ROLE.md)). R3 to R5 into a dummy load.
6. Free heap and least-free stack after an hour of use, then the dedicated image.
7. The Hebrew screens on the real panel: direction, cut texts, readability outdoors.

## Next step

S7 applies request 001 and records the staging result. S2 removes the two secrets of request 003. Then the coordinator decides whether the gate enters
the dedicated and engineering images; until then S3 changes no production profile for it.
