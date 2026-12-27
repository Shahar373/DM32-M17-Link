<!-- SPDX-License-Identifier: MIT -->
# FP3.1 risks

2026-12-24. Radio-level risks of the installed image stay in [fp3/RISKS.md](../fp3/RISKS.md). H / M / L = impact.

| ID | Risk | Impact | Handling | Owner |
|---|---|---|---|---|
| X-1 | ST-02 not done while radios are in use: silent corruption of settings, codeplug or other buffers | H | current backup first; ST-02 with the used-radio procedure | owner, S7 |
| X-2 | Data line = PTT line: a latch under two-way traffic; operator PTT unseen during host TX (R17, R18) | H | half-duplex rules stay; HW-G gates; PD-40 not promised during host TX | S4, S3 |
| X-3 | Almost no resource headroom: 1,800 B flash, 2,457 B RAM, stacks 8 B (radio, start), 20 B (dmr) and 28 B (ui) above their floors | H | `full` frozen; removals in `dedicated` before additions; comparisons per change | S3 |
| X-4 | The 85 % limits are not automatically enforced | M | S3 adds the check to the profile build | S3 |
| X-5 | No unique radio ID; a wrong-radio or wrong-image write | H | fingerprint binding before any write | S1, S3 |
| X-6 | The write tool is external (private repository); the updater depends on it | H | decided (ID-2): verified adapter, conditions in [UPDATE_ARCHITECTURE](UPDATE_ARCHITECTURE.md#adapter-for-the-external-write-tool) | S1 |
| X-7 | No data-flash restore: a data-format change cannot be rolled back | H | no format change in FP3.1 without its own plan | S3 |
| X-8 | Transmission reported without a recorded TX approval; software sessions might treat OR-2 as authorization | H | it is not; every RF step needs the owner | all |
| X-9 | Two gateways; Studio and launcher on the old one | M | A-1; S2 moves Studio | S4, S2 |
| X-10 | Hotspot files cause merge conflicts | M | single owners, router and feature split first | S4, S7 |
| X-11 | Studio and SDK tools open ports without a lock: two writers on a PTT line | H | C3 before any new serial feature | S2, S4 |
| X-12 | GitHub Releases / on-demand builds versus no-publishing rule and open licences (c2fx tables, IMBE) | H | ID-1: provider disabled pending distribution review; private builds only | owner |
| X-13 | Build reproducibility depends on network fetches of pinned upstreams and on the exact commit | M | record pins and toolchain in the manifest; keep verified artifacts | S1, S3 |
| X-14 | A gateway DB migration or new TOML section blocks rollback | M | S4 only; stated rollback; DB backup | S4 |
| X-15 | The event socket `/api/v1/ws` checks no Origin (read in `vgw/api/__init__.py`; the audio sockets do); SameSite=Strict is its only cross-site guard. It only sends events | M | close before install or write routes exist | S4 |
| X-16 | QtWebEngine size or behaviour unsuitable | M | spike before commitment | S2 |
| X-17 | "Under 180 s" not reachable at 115200 except for application-only updates | M | measure; do not drop read-back | S1 |
| X-18 | A simulation result read as an RF or range claim | M | evidence labels ([TEST_MATRIX](TEST_MATRIX.md)) | all |
| X-19 | Review tests live only on a side branch (ST-02 is integrated since Phase 1) | L | take them when their area is touched | S7 |
| X-20 | Codec material, dumps or merged images committed by mistake; `.gitignore` refuses `*.bin` since the updater's merge | H | work outside the repository | all, S7 |
| X-21 | Automatic role switching from a cable or a stale session | H | C5 evidence rules; lose evidence → handheld, permission dropped | S4, S3 |
| X-22 | Endurance and reproducibility workflows cannot start from this branch | — | **closed** for FP3.1 by [VALIDATION](VALIDATION.md) | S7 |
| X-23 | `st02.py` opens the serial port without the `DeviceLock` (C3): on Linux a gateway could hold the same line | M | run it only on the Windows PC as documented, cable not on the Pi; a lock is added if the program is ever changed | S7 |
| X-24 | Two programs on the radio's port during a firmware write: the updater locks elsewhere, or a Phase 10 gateway wakes up | **H** | **handled in software**: C3 rules 3 and 4, gates I-4 to I-7, I-13, I-15; folder rights on a real Pi are not tested | S1, S4 |
| X-25 | An update shown as successful although nobody saw the radio start | **H** | **handled in software**: facts of C7, gates I-9, I-16, I-17; not seen on a radio | S1 |
| X-26 | SDK commands open the radio's port without the lock and can write into a firmware write | – | **closed**: OW-1, `37bbd3e2`. A user who may not lock in a gateway's folder can no longer open a port there; the group and folder rights on a Pi are **not tested** | S4 |
| X-27 | The gateway works on a developer's Python 3.13 and does not start on the Pi's 3.11 | M | S4-5; syntax check with 3.11 in CI | S4, S7 |
| X-28 | A profile that nobody builds locally stops building (S3-1) | M | **handled**: S3-1 fixed at its cause; S3's workflow builds all profiles, and a host test makes the language tables of each | S3, S7 |
| X-29 | A codeplug backup carries passwords or the serial number to other people | M | the radio's passwords and keys are erased before a snapshot exists (S2-12); the serial number stays in; the read and the export say so | S2 |
| X-30 | A change meant for a prototype moves bytes in the frozen `full` image | M | found in review of the write gate, which is not merged. **handled**: `tools/fwmatrix/frozen_images.sh` compares 39 images byte for byte in S3's workflow | S3, S7 |
| X-33 | The updater says that a half-written radio starts as usual (S8-40), forgets an interrupted write (S8-42, 43, 44), and opens the port before the radio is off (S8-41) | **H** | corrected; closed by Session 8, S8-44 by S7 after a second round. HW-G2 before a real port; one updating computer for each radio | S1 |
| X-31 | DTR and RTS are raised when a port is opened; nobody has measured what that does on this cable (S8-33, S8-41) | **H** | HW-G2 on a dummy load before the first connection; lines inactive where the software can do it | S4, S1, owner |
| X-34 | After the update nothing new is stored on the map's history, and somebody looks for a fault or misses a drive (S8-22) | M | **on purpose**: storing needs an opt-in. The pages say it at the place of the track and link to the switch; old points stay. Before a field run that needs a track: switch "storing" on | owner |
| X-32 | On one Pi with the Home Station and the vehicle gateway, both services want to own `/run/m17link` with different rights; the Home Station's file wins by name and the vehicle gateway cannot lock (S8-38) | L | it fails on the safe side: the gateway does not open the port. Which accounts share a group is decided at the installation; not changed here | S7, owner |

## Contradictions and infeasible assumptions

Listed with proposed handling in [PRODUCT_DECISIONS.md](PRODUCT_DECISIONS.md#conflicts-and-open-questions). The hard ones: publishing
firmware (C-1), local PTT priority during host transmission (C-4), a 180 s budget including backup (C-3), and ST-02's
"no writes yet" precondition (C-8).
