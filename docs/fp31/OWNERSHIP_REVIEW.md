<!-- SPDX-License-Identifier: MIT -->
# Who may have the radio's serial port: review of every program

2026-12-24. Owner: S7. HOST / SIMULATION: real processes, a pseudo-terminal as the cable, no radio. Rules: contract C3.
Tests: [`tests/fp31_integration`](../../tests/fp31_integration/test_ownership.py), in `gateway-ci`; a skip fails the job.

## Result by program

| Program | Locks before it opens | Folders | Generation | Killed: port free | Tree tested |
|---|---|---|---|---|---|
| S4 Gateway | yes | shared, and Phase 10's | keeps it across two restarts, never reused | yes | integration; S4 `0c8fda0c` |
| Phase 10 gateway | yes | **its own only** | none | yes | integration |
| Diagnostics `m17kiss.py`, `tnc_status.py` | yes, **new in this phase** | all known ones | none | yes | integration |
| `m17link.lease.hold_port` | yes | one; the named ones too at S4 `0c8fda0c` | carries it | yes | both |
| S2 CPS, direct and managed | yes | all known ones; managed: those the gateway names | carries and confirms it | yes | S2 `0afd59d5` |
| Studio, S2's version | yes | all known ones | none | yes | S2 `0afd59d5` |
| S1 updater, direct | yes | the ones it is given; by default **one** | none | yes | S1 `80938598` |
| S1 updater, managed | yes; it failed at `68babbfc` | the named ones, but **leaves out one it cannot see** (S1-11) | carries and confirms it | yes | S1 `80938598` |
| Legacy Studio, integration branch | **no** | none | none | does not apply | by reading |
| SDK `data_only`, `webstatus`, `DataOnlySession`, `FileTransferSession` | **no**: they write into a port that another program holds | none | none | does not apply | all trees |
| `st02.py` | **no** (X-23) | none | none | does not apply | by reading |

The branches of S1, S2 and S4 were tested together in a merge of `92c007d9`, S4 `ed4997a2`, S2 `0afd59d5` and S1 `80938598`. It merges without a conflict and was thrown away ([run 51691675447](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51691675447)).
There, all ownership tests pass, with the managed hand-overs of S1 and S2 as real processes.

## Compatibility

- **Key:** all use `devlock.key_for`. S2 also reads `\\.\COM5` and `COM5` as one port.
- **Folder:** this is the weak point. `default_run_dir()` depends on who runs the program: the service gets `/run/m17link`, a normal user a temporary folder. Two programs
  with the same key and different folders do not see each other. So a direct program locks in **every** known folder, and a managed one in exactly the folders the gateway names.
- **Generation:** only the gateway counts. It is stored before the port is closed. An old one is refused with 409, also after a restart.
- **Life of a lease with every process killed once:** passes. The restarted gateway writes nothing into a port that is not its own, and a dead holder leaves `returned`, which only a person resumes.

## Findings

| # | Owner | Finding | Wanted | Blocks |
|---|---|---|---|---|
| OW-1 | S4 | the SDK's own commands and sessions open without a lock | take it in `SerialTransport` or in each command; then their entry leaves `OPEN` in the test | S1 merge |
| OW-2 | S2 | Studio on the integration branch opens without a lock; S2's branch has the fix | S2's next package | S1 merge |
| OW-3 | S4 | [S4-1](UPDATER_REVIEW.md#s4): folders not named on the integration branch. The test shows it as it is | S4's fix at `aa29b92e` | S1 merge |
| OW-4 | S1 | S1-11, at `80938598` | [UPDATER_REVIEW](UPDATER_REVIEW.md#s1) | S1 merge |
| OW-5 | S7 | `st02.py` | a lock before its next use; its kit pins stay valid until then | ST-02 on a computer with a gateway |
| OW-6 | S7 | Phase 10 sets DTR and RTS inactive **after** opening, the SDK before. Whether this can key PTT for a moment is **not tested** | look at it before Phase 10 is used again | no |

Not covered: Windows (S2 and `tests/sdk` test the lock there), real USB adapters, a cable pulled out.
