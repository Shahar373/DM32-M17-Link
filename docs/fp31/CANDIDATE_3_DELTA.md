<!-- SPDX-License-Identifier: MIT -->
# Candidate 3: what may change, and the checklist

S7, 2026-12-26. **There is no candidate 3 yet.** Candidate 2 stays as it is: `08b389239e9d8e097c8372f0bfbeaf17540edb17`, with its [report](CANDIDATE_2.md) and [evidence](evidence/README.md).

## Allowed in

Corrections only. A line that is not here needs the coordinator.

| # | Change | Owner | Needs first | State |
|---|---|---|---|---|
| 1 | S6-7: comparison of clocks; no match is `null` | S6 | – | waits for S6's user to type the word in that session |
| 2 | S6-8: intervals and "met" with few calls | S6 | – | the same |
| 3 | S6-11: damaged map files are reported, one scan for many viewers | S6 | – | the same |
| 4 | G-16: the lab's screen check without S5's results; then S7 adds it to CI | S6, S7 | 3 | the same |
| 5 | S6-13: one sentence in the RF lab's help | S6 | – | the same |
| 6 | Findings of Session 8 | by finding | – | S8-20 received and reproduced; the full report is awaited; table below |
| 7 | **D-1** ([direction](D1_DIRECTION.md)) | S3, S4, S7 | Session 8's findings **and** the coordinator's go | **not to be started.** If it comes, S7 proposes a candidate of its own for it |
| 8 | Already on the branch after candidate 2: S7's guard test for writes, the kept evidence, documents | S7 | – | no product file |

**Not in:** writing the codeplug, a staging area, the gate in a production image ([CPS_WRITE_STATUS](CPS_WRITE_STATUS.md)), S5's research, remote configuration, new screens, other features, a change of the RadioFoundry pin.

**Known and staying, unless Session 8 says otherwise:** local PTT is not immediate during a computer's transmission, 0.9 to 1.1 s in simulation, and the key may have to be pressed again ([PTT_TIMING](PTT_TIMING.md)); S3-7, the held key; S4-15; S4-11; G-5d.

## Session 8's findings

S7 copies each finding here **in the reviewer's own words**, before anybody answers it.

| ID | Finding, file and line | Severity (S8) | Reproduced by S7 | Owner | Owner's answer | Fix | S8's test, unchanged | Closed by |
|---|---|---|---|---|---|---|---|---|
| **S8-20** | [the full text](evidence/s8-findings/S8-20/README.md): Telegram sends that never left the computer become `UNCERTAIN` and are never sent again. `telegram/transport.py:257-261` | P1 | **yes**, HOST, own probe | S4 | – | – | comes with its report | open |
| S7-5 (S7, found while reproducing) | a damaged answer from Telegram leaves the row in `SENDING` until a restart ([same page](evidence/s8-findings/S8-20/README.md)) | S7: P3 | – | S4 | – | – | – | open |

Session 8's full report has not arrived.

1. S7 reproduces it on `08b38923`, unchanged, and writes down the output. "Not reproduced" goes back to Session 8; it is not a closure.
2. The owner fixes it on its own branch with its own test, which fails before the fix.
3. **Session 8's own test is kept beside it, unchanged**, on its branch and with its result before and after. An owner does not edit it. If it is wrong, both versions and the reason are recorded.
4. Where an owner disagrees, both texts stay in the table and the coordinator decides. S7 does not lower a severity.
5. A finding is closed by S7's run on the merged tree, or by Session 8. Never by its owner alone.
6. A high finding on transmission, receipts, the port or the updater stops candidate 3 until it is closed.

## Checks for each change

- [ ] Only the owner's files (`tools/fp31/check_ownership.py`), one commit for one finding
- [ ] A test that fails before the change; S7 has seen it fail
- [ ] Read by S7; nothing outside the finding
- [ ] No check, limit or test weakened or skipped
- [ ] Contracts: unchanged, or an additive revision that both sides agreed to
- [ ] FP3's installed radio and gateway behave as before

## Checks before the source is named

Lessons of candidate 2 are in **bold**: three tries were rejected.

- [ ] `git diff 08b38923..NEW` read whole, and each changed product file belongs to a line above
- [ ] **Every suite on the merged tree before the push**, also `tests/integration` and `tests/fp31_studio` beside a prepared firmware tree
- [ ] Firmware files unchanged → the fixed-time hashes equal candidate 2's: full `51ced300…`, base `2d501647…`, dedicated `cdc92339…`, engineering `febbb468…`. Changed → stack gate, free memory and [RESOURCE_BUDGET](RESOURCE_BUDGET.md)
- [ ] Two clean real builds of the four profiles, equal
- [ ] `test_cps_writes_disabled` green and not edited
- [ ] `mutate_receipts.py`: each rule noticed, if a role or receipt file changed
- [ ] Contracts, ownership, links

## Checks before it is called a candidate

- [ ] `ci`, `gateway-ci`, `sdr-modem`, updater, Studio and firmware workflows on exactly this source; one that did not start is named, with the last source it passed on
- [ ] 30 minutes: `gateway,lease,apps,storage,sdr,firmware`, new and clean, with the expected hashes
- [ ] Two hours, `gateway`, if a gateway or lease file changed; `apps` if maps or home changed; `sdr` if the receiver changed. Otherwise candidate 2's run is quoted as **candidate 2's**. Two hours need the coordinator's approval
- [ ] **The numbers read in the artifact, not only the colour of the job**: heartbeats, sessions, sent by itself = 0, gaps = 0, nothing left unchecked
- [ ] Red runs classified and kept apart; a red run is never read again as a pass
- [ ] The artifacts kept in [evidence](evidence/README.md) with GitHub's digests
- [ ] Report, review package, coordination, status; what is not verified is said

Hardware, flashing, the Pi, a release and `main` are outside this list.
