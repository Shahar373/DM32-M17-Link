<!-- SPDX-License-Identifier: MIT -->
# FP3.1 risks

2026-12-24. Radio-level risks of the installed image stay in [fp3/RISKS.md](../fp3/RISKS.md). H / M / L = impact.

| ID | Risk | Impact | Handling | Owner |
|---|---|---|---|---|
| X-1 | ST-02 not done while radios are in use: silent corruption of settings, codeplug or other buffers | H | current backup first; ST-02 with the used-radio procedure | owner, S7 |
| X-2 | Data line = PTT line: a latch under two-way traffic; operator PTT unseen during host TX (R17, R18) | H | half-duplex rules stay; HW-G gates; PD-40 not promised during host TX | S4, S3 |
| X-3 | Almost no resource headroom: 1,800 B flash, 2,457 B RAM, 28 B UI stack above floor | H | `full` frozen; removals in `dedicated` before additions; comparisons per change | S3 |
| X-4 | The 85 % limits are not automatically enforced | M | S3 adds the check to the profile build | S3 |
| X-5 | No unique radio ID; a wrong-radio or wrong-image write | H | fingerprint binding before any write | S1, S3 |
| X-6 | The write tool is external (private repository); the updater depends on it | H | owner confirms the S1 approach before it is built | owner, S1 |
| X-7 | No data-flash restore: a data-format change cannot be rolled back | H | no format change in FP3.1 without its own plan | S3 |
| X-8 | Transmission reported without a recorded TX approval; software sessions might treat OR-2 as authorization | H | it is not; every RF step needs the owner | all |
| X-9 | Two gateways; Studio and launcher on the old one | M | A-1; S2 moves Studio | S4, S2 |
| X-10 | Hotspot files cause merge conflicts | M | single owners, router and feature split first | S4, S7 |
| X-11 | Studio and SDK tools open ports without a lock: two writers on a PTT line | H | C3 before any new serial feature | S2, S4 |
| X-12 | GitHub Releases / on-demand builds versus no-publishing rule and open licences (c2fx tables, IMBE) | H | provider disabled; private builds only | owner |
| X-13 | Build reproducibility depends on network fetches of pinned upstreams and on the exact commit | M | record pins and toolchain in the manifest; keep verified artifacts | S1, S3 |
| X-14 | A gateway DB migration or new TOML section blocks rollback | M | S4 only; stated rollback; DB backup | S4 |
| X-15 | The event socket `/api/v1/ws` checks no Origin (read in `vgw/api/__init__.py`; the audio sockets do); SameSite=Strict is its only cross-site guard. It only sends events | M | close before install or write routes exist | S4 |
| X-16 | QtWebEngine size or behaviour unsuitable | M | spike before commitment | S2 |
| X-17 | "Under 180 s" not reachable at 115200 except for application-only updates | M | measure; do not drop read-back | S1 |
| X-18 | A simulation result read as an RF or range claim | M | evidence labels ([TEST_MATRIX](TEST_MATRIX.md)) | all |
| X-19 | ST-02 program and review tests live only on side branches | M | take `st02` in the first integration change | S7 |
| X-20 | Codec material, dumps or merged images committed by mistake; `.gitignore` has no `*.bin` rule | H | work outside the repository; S7 adds ignore rules in integration | all, S7 |
| X-21 | Automatic role switching from a cable or a stale session | H | C5 evidence rules; lose evidence → handheld, permission dropped | S4, S3 |

## Contradictions and infeasible assumptions

Listed with proposed handling in [PRODUCT_DECISIONS.md](PRODUCT_DECISIONS.md#conflicts-and-open-questions). The hard ones: publishing
firmware (C-1), local PTT priority during host transmission (C-4), a 180 s budget including backup (C-3), and ST-02's
"no writes yet" precondition (C-8).
