<!-- SPDX-License-Identifier: MIT -->
# Candidate 4: is it ready?

S7, 2026-12-29. For the owner. **Source: `83e6afc93886c21ca086c97ae0d1b973089e3027`**, branch `integration/field-preview-3.1`.

**On a computer: yes.** Session 8 accepted it on 2026-12-29 as the host candidate for controlled hardware acceptance ([review](s8/CANDIDATE_4_REVIEW.md)); no open P0, P1 or P2 of this candidate stops it.
**On a radio or the Raspberry Pi: no.** Nothing in it has run there. Everything below "proof" is HOST, SIMULATION, SYNTHETIC or BUILD, and the acceptance permits no step on a radio.

## Proof

| | Result |
|---|---|
| CI | ten of ten workflows success; one job needed a second attempt after a runner fault ([how](CANDIDATE_4.md#runs-of-the-frozen-source)) |
| Long runs | 30 minutes: 82 of 82 checks. Two hours: 48 of 48 ([values](VALIDATION.md#the-fourth-candidate-83e6afc9), [originals](evidence/README.md)) |
| Voice from the gateway, S8-74 and S8-77 | real gateway against the whole radio's own code: 17 of 17 with each of the two images |
| "Sent" in Studio, S8-80 | 10 of 10 with each of the two images |
| Firmware | the same bytes from CI, S7 and Session 8 |

| Image | SHA-256 |
|---|---|
| `m17link-fp3-full` | `612b76f27b3d307e0c0e3950698e150b2ce665079c62b28f4b1eacdfa7ce11cf` |
| `m17link-dedicated` | `210b4403eeaf18e6514046808ddf3e8acd092a4f3704e7c7093a8c6adfc9e0fe` |
| `m17link-engineering` | `94be9319e5532a4fb8fbaf59fac1957b36eb023aeea3e217d8b1ac54268041b2` |
| `m17link-fp3-base` | `6f9357a06268cdd244db37ecf6f6394e9643d5529e4fcbc246d0033e286d3d37` |
| **way back:** the program in both radios now, `5ea1b0d` | `b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be` |

An approval names one of these hashes. A later commit, even of documents, builds other hashes: an image for a radio is built from `83e6afc9` and nothing else.

## Session 8's nine verdicts

| | Subject | Verdict |
|---|---|---|
| 1 | Development on a computer | **GO** |
| 2 | Demonstration on Windows | **GO** for the package `055f4c21…`, cable and radios unplugged ([review](s8/BENCH_DRAFTS_REVIEW.md)) |
| 3 | Read-only inspection of a radio | CONDITIONAL GO |
| 4 | ST-02 | `st02.py`: NO-GO, it cannot run ([S8-81](s8/GATES_RADIO_A_REVIEW.md#s8-81)). By reading, **radio A only: CONDITIONAL GO** for `idle`, `hd_selftest`, `soft_reset` ([conditions](s8/BENCH_DRAFTS_REVIEW.md)). Signal parts and radio B: NO-GO. The [packages](bench-packages/RESULT.md) for HW-G2 and ST-02: demonstration and preflight **GO** for the first bytes; the corrected ones wait for Session 8, and no real run before that ([review](s8/BENCH_PACKAGES_REVIEW.md)) |
| 5 | First controlled installation | **NO-GO** |
| 6 | Gateway on the Raspberry Pi | **NO-GO** |
| 7 | Writing the codeplug | **NO-GO**, stays disabled |
| 8 | RF in the field | **NO-GO** |
| 9 | D-1 | CONDITIONAL GO as a design, **NO-GO** for a build |

## Gates before the first installation

In this order ([HARDWARE_ORDER](HARDWARE_ORDER.md)), each with the owner's own yes for one named radio. None was started.

| | Gate | Writes to the radio | Closed when |
|---|---|---|---|
| 1 | **The way back exists** | nothing | the file `b880de69…` lies in two places and its hash was read there |
| 2 | **HW-G2 on radio A**, on a dummy load, TX inhibit on, both controls | nothing | no flash of the lamp while the port is opened in each way, USB pulled, the PC restarted |
| 3 | **Inspection and fresh backups** | nothing | both memories read twice, equal |
| 4 | ST-02 by reading: `idle`, `hd_selftest`, `soft_reset`. A condition of the first install by the owner's decision | nothing | all three PASS |
| 5 | **Rehearsal** with the installed version | 0 sectors: only what differs is written | started, identified, read and compared |
| 6 | **Decision in writing** | – | image with full hash, radio, PC, day |

Then the first installation; **right after it the way back is proved by going back** to `b880de69…` and forward again; and [HARDWARE_ACCEPTANCE](HARDWARE_ACCEPTANCE.md). **For the gateway on the Pi besides:** S8-37, one real installation there.

## Decisions that only the owner can make

1. **Radio A is written first:** chosen by the owner on 2026-12-29 as the preferred radio. That approves no step.
2. **ST-02: decided on 2026-12-29.** One engineering install on A may come before the parts that need a signal, under [eleven conditions](RADIO_A_PLAN.md#the-owners-conditions-for-the-first-installation). The plan is approved in principle, no physical step is.
3. **Which image first: decided,** `m17link-engineering`, in principle; `m17link-dedicated` only after the whole ST-02. The losses still need a written yes, with the approval of the installation.
4. **The first steps:** find the file `b880de69…`, and get a dummy load ([what and where](GATES_REASSESSMENT.md#minimum-equipment)). No radio, no write.
5. **S6's four commits**, which exist in its stopped session only. Not needed for this candidate.

## Known limits

- PTT: the radio's program sees the key only where the hardware lets it; immediate priority of the operator's key is not promised ([PTT_TIMING](PTT_TIMING.md)).
- "Sent" means transmitted by this radio through the last frame. "Delivered" is the other station's receipt only.
- Older firmware that numbers its packets but does not report their end is believed when it has taken a packet and counted a burst (S8-80's rest, accepted by Session 8). The installed program and every FP3.1 image do report it, by source. S4's correction `c231f2c0` came after the freeze: not reviewed, not in it.
- `m17link-fp3-full` has 1,712 bytes left under its 85 % line.
- S4 saw one failure in `tests/gateway` once and did not keep its name. It did not come back in seven more runs by S7. The cause is unknown.
- Open, P3: S8-79. Open on purpose: S8-02 and 04 (D-1), S8-10, 12 and 13 (writing the codeplug).
- Not shown by anything here: the real flash, the channels across an installation, audio, RF, range.

**Long Range Data is not in it.** No LRD firmware or modem code is on this branch, only documents. The laboratory has its own image, approval and place after the release's own steps ([review](lrd/LAB_PROFILE.md)); it adds no gate here.

**What ends this acceptance:** any change of product source, tests or workflows. Documents and evidence do not.
