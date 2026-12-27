<!-- SPDX-License-Identifier: MIT -->
# S1's answer to UPDATER_REVIEW

## S8-40 (Session 8, 2026-12-26)

| Finding | Status | What, and the evidence |
|---|---|---|
| S8-40 "the radio was not written" over a half-written radio | FIXED AND TESTED | the advice comes from the journal's open installation of that radio; an action that wrote nothing says only that about itself. `test_advice.py` (all 5 failed before). The journal is this computer's only (S8-44, open) |

Run: this branch `tests/fp31_updater` 244 passed, 2 skipped (Qt window; 19 passed with PySide6). Integration with
`updater/` and `tests/fp31_updater` laid over it: `tests/fp31_integration` 80 passed.

**Not started:** S8-41 to S8-52 wait for the owner's word (S8-41 adds an operator confirmation and changes contract C7).

## S8-30, found by Session 8, reproduced by S7 (2026-12-26)

| Finding | Status | What, and the evidence |
|---|---|---|
| S8-30 direct mode did not look in `/run/m17link` when the user cannot write `/run` | FIXED AND TESTED | `LocalLease()` locks every folder of `m17link.portlock.known_dirs()` (the same two here until the SDK on this branch has it); the Windows window names the folder it cannot lock. `test_direct_folders.py` (5 of its 6 cases failed before), `test_controller.py`. Temporary folders stand in for the real ones; no Pi |

Run: this branch `tests/fp31_updater` 239 passed, 2 skipped (both Qt window tests: no PySide6 there; with it
`test_controller.py` 19 passed). Integration `d0b115a3` with the changed files laid over it: `tests/fp31_integration`
80 passed; its `participants.py` still hands `LocalLease` both folders (S7 changes it).

## S1-13 and S1-14, found by S7 on S4's locking package (2026-12-25)

| Finding | Status | What, and the evidence |
|---|---|---|
| S1-13 a folder that cannot be locked was reported as "another program has the port" | FIXED AND TESTED | only a real holder is `port_busy`; `test_permission_failures`, `test_a_competing_phase_10_gateway` |
| S1-14 a broken link was taken for a folder that is not there | FIXED AND TESTED | `m17link.portlock.present` where the SDK has it, the same rule here until it does; `test_a_broken_link_is_not_a_folder_that_is_not_there` |

On integration `37bbd3e2` with S1's folders laid over it (throwaway checkout, not merged into this branch):
`tests/fp31_integration` 80 passed; `tests/fp31` 66 passed; `tests/fp31_updater` 232 passed, 2 skipped (Qt window: no
PySide6 there; "today's gateway is refused": needs a gateway that reports 1). On this branch: 233 passed, 1 skipped (Qt
window); `test_controller.py` with PySide6: 18 passed.

## Contracts revision 3: S1-11 and S1-12 (2026-12-25)

HOST / SIMULATION only. `1c8de324` is merged (`a249044`).

| Finding | Status | What, and the evidence |
|---|---|---|
| S1-11 a lock folder that cannot be seen was skipped | FIXED AND TESTED (the updater); the gateway's own half is request 008 | every folder the gateway names, and the configured Phase 10 folder unless it certainly does not exist, is locked or the job is `lock_folder_unusable`: no port, no session, locks released, cable given back and recorded. Direct mode locks it too. `test_lock_folders.py` (15 of its 16 cases fail on the old code), S7's `test_a_named_folder_that_cannot_be_locked_ends_the_job` |
| S1-12 revision 3 | FIXED AND TESTED | `firmware_installed`, `gateway_next` in the job and `update.gateway`; five lines in both screens; after a good installation nothing offers a write; `test_answers.py`, `test_outcomes.py`, S7's scenarios |

**Manual cable return** is refused while any installation on this computer is unresolved (flash, start or identity), and
resumes only the generation this updater took. This replaces the "flash is verified" judgement below.

**Run on a local merge** of `1c8de324`, S4 `39d0f85`, S2 `b33054b` and S1 `f12df7a` (`tools/fp31/composite.py make`,
not pushed; the later commits change documents, screenshots and S1's workflow only):

| Suite | Result |
|---|---|
| `tests/fp31_integration` | 66 passed, 0 skipped |
| `tests/fp31_updater` | 230 passed, 2 skipped: the Qt window test (no PySide6 in that environment; passed on the S1 branch with it), and "today's gateway is refused" (needs a gateway that reports 1) |
| `tests/fp31` | 65 passed, **1 failed**: `test_a_temporary_branch_starts_its_own_workflow_and_nothing_else` rejects `fp31-s2-studio.yml` (S2) |
| `gateway` `test_fp31_*` and `test_devlocks.py` | 80 passed, **1 failed**, 1 skipped (the S6 laboratory is not in this build): `test_fp31_s2_lease.py::test_the_gateway_is_refused_as_merged` expects a gateway without contracts 2 |

## Contracts revision 2 (2026-12-24, as reported then)

2026-12-24. HOST / SIMULATION only; no radio, no Pi, no RF. Base: coordination revision `60333a17`, merged.

**Cross-session results** (S4 `0c8fda0`, which has S4-1 to S4-4; no stand-in there):

- `test_s4_integration.py`: 21 passed, 1 skipped (the "old gateway is refused" test, which needs one that reports 1).
- Throwaway local merge of `integration/field-preview-3.1` @ `92c007d`, S4 `0c8fda0` and this branch (merged cleanly,
  not pushed): `tests/fp31_updater` 201 passed, 2 skipped; `tests/fp31_integration` 22 passed, 1 failed:
  `test_updater_gate` wants `test_updater_scenarios.py` (I-1 to I-14), which is not written.
- This branch alone still holds the old S4 code (contracts 1): there the managed tests use a labelled stand-in, and one
  test shows that gateway refused.

GET_INFO is answered by a test function: the flasher's simulated radio has no host interface.

| Finding | Status | What, and the evidence |
|---|---|---|
| S1-1 owner, the gateway's error code | FIXED AND TESTED | full body; `stop_unconfirmed`, `tx_active`, `port_busy`, `lease_busy`… reach the operator. Real S4, `test_lease.py` |
| S1-2 returned `lock_dir`, `port`, `key`, `generation` | FIXED AND TESTED | `m17link.lease.hold_port` only; confirmed `held` by this pid, again before the first write; `resume` during the write is `port_busy`. Real S4 |
| S1-2 `extra_lock_dirs` | FIXED AND TESTED | the listed directory is locked while writing. Real S4 `0c8fda0` |
| S1-3 no fallback | FIXED AND TESTED | mode chosen at start; unreachable, 401/403/404/409/422/429/5xx, bad JSON, incomplete grant: no port opened. Real S4 stopped before the job and before the first write |
| S1-4 unconfirmed boot | FIXED AND TESTED | UNKNOWN `boot_unconfirmed`, not recorded as working, no resume, `check` settles it |
| S1-5 GET_INFO for recovery | FIXED AND TESTED | `recover` asks too; the operator's word is enough only for stock or a manifest with `get_info: false` |
| S1-6 missing callsign | FIXED AND TESTED | identity `unknown` |
| S1-7 gateway result | FIXED AND TESTED | `restored` only after `resume`, then `gateway` with that generation, radio connected, TX not armed; else `not_restored`/`unknown`; `update.gateway` event. Real S4 |
| S1-8 `build(ctx)`, `NAME` | FIXED AND TESTED | mounted by S4's loader without the stand-in's help; 401, 403, CSRF |
| S1-9 unresolved blocks | FIXED AND TESTED | until a DONE `check` or recovery, also for an identity mismatch |
| S1-10 U-8 | FIXED BUT NOT INTEGRATION TESTED | document only: marked deferred, simulation only |

Also done: the `check` job; `data.facts`, `next`, `success`; all 16 rows of `update_outcomes.json` produced by the
updater (`test_outcomes.py`); the confirmation of UPDATE_ARCHITECTURE (digits at approval, a summary screen and a button
naming the radio at start, both server checks kept).

Two judgements to check: a job stopped before the lease reports `gateway: unknown` (request 006); and an operator may
still hand a kept cable back explicitly ("give back") when the flash is verified. It confirms nothing about the radio.

## Session 8's findings (2026-12-26)

HOST or SIMULATION unless said otherwise. Nothing here was tried on a radio or a Raspberry Pi.

| Finding | What changed | Commit |
|---|---|---|
| S8-41 | the port is opened only after "radio off" is confirmed | `5fbd162` |
| S8-42, 43 | jobs are ordered by a rising number; an unreadable journal file is an open installation | `78ff09a` |
| S8-44 (warning) | an installed program this computer does not know is said, and does not replace the way back | `78ff09a` |
| S8-45 | the port and lease are given back when recording fails; room is checked first | `78ff09a` |
| S8-50 | a saved image is read back before it is announced | `78ff09a` |
| S8-47, 48 | every manifest field is validated; the FP3.1 profiles are built with their capability bits and exported | `ee5a3a9` |
| S8-49, 51, 52, 57 | window close refused while busy; approval covers the manifest; texts say only what was asked | `ee5a3a9` |
| S8-37 (folder, user) | `install.sh RADIOFOUNDRY USER`; tested with stubbed system commands, not on a Pi | `1c0d1d5` |
| S8-32 d | the flasher's port was already exclusive; now tested on a pseudo terminal | `aa07151` |
| S8-46 | a test for each of S8's eleven mutations (each caught singly, control green), and for those of S1's own sweep | `15261d5`, `249c60d` |
| S1-15 | a later restart is credited only to the image that job wrote | `249c60d` |

Known limits:

- S8-44: the rule "one updating computer per radio" is text; nothing enforces it.
- S8-48: the capability bits follow the build flags; bit 20 (`IDENT`) is not named, because it depends on more than a flag.
  Nothing was compared with a radio's answer.
- S8-51: approvals made before this change are asked again.
- S8-41: DTR and RTS at opening are left as the pinned loader opens them (HW-G2 measures).

### After Session 8's second review (2026-12-26)

- **S8-44, reopened and corrected.** A program nobody here knows is never the way back, also on a computer with no earlier
  one. "The last version that worked" is only one that was seen to work; with none, recovery is "before" (a known program)
  or a chosen approved package, and the screen says so. This changes two older tests that expected the unknown program to
  be written back.
- **S8-58.** A DONE check answers for the damaged journal file that its recovery covered.
- **S8-59.** A test each: the lease confirmed after the wait, the backup read back, one radio not answering for another.
- **S8-60.** The program saved before a write that nobody here knew is offered by its own name only, with a warning and
  its own confirmation digits; never as "last that worked" or the plain recovery. Before a first update the window and page
  say to add and approve the running version first, and `gateway/deployment/updater/README_HE.md` has the step.
- **S8-61.** The offer of the saved program ends once it, or a later version, was seen to work.
