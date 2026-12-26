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
| `m17link.lease.hold_port` | yes | managed: exactly the named ones; else all known ones; all or none | carries it | yes | integration `37bbd3e2` |
| S2 CPS, direct and managed | yes | all known ones; managed: those the gateway names | carries and confirms it | yes | integration `37bbd3e2` |
| Studio | yes | all known ones | none | yes | integration `37bbd3e2` |
| S1 updater, direct | yes | all known ones; one that cannot be locked stops it. **Until `05f12e28` it missed `/run/m17link` when an ordinary user started it (S8-30); this page said otherwise** | none | yes | merge of S1 `05f12e28` |
| Diagnostics over RadioFoundry's client: `fw_identify`, `hw_collect`, `m17_packet_report`, `devdiag`, `fwval`, preflight, the FP3 kit | yes, **since `dec0bd7e`** (S8-31) | all known ones | none | by the kernel | integration `690ae189` |
| S1 updater, managed | yes | exactly the named ones; one that cannot be locked stops it before the port is opened | carries and confirms it | yes | merge of S1 `c4346a12` |
| Studio's older views | yes, through the SDK's `SerialTransport` | all known ones | none | not tested alone | by reading |
| SDK `data_only`, `webstatus`, `DataOnlySession`, `FileTransferSession` | yes, since S4's package; the port is closed before the lock goes | all known ones | none | by the kernel | integration `37bbd3e2` |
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
| OW-1 | S4 | the SDK's own commands and sessions opened without a lock | **closed**, `37bbd3e2`; the test is now a gate | – |
| OW-2 | S2 | Studio opened without a lock | **closed**, S2 merged at `80c98c56` | – |
| OW-3 | S4 | folders not named by the gateway ([S4-1](UPDATER_REVIEW.md#s4)) | **closed**, `37bbd3e2` | – |
| OW-4 | S1 | S1-11, S1-14 | **closed** ([UPDATER_REVIEW](UPDATER_REVIEW.md)) | – |
| OW-5 | S7 | `st02.py` | a lock before its next use; its kit pins stay valid until then | ST-02 on a computer with a gateway |
| OW-6 | S4 | Phase 10's class sets DTR and RTS inactive **after** opening, the SDK before. **The vehicle gateway uses that class too** (S8-33). Whether this can key PTT for a moment is **not known** | open with both inactive | the gateway's first connection in acceptance, or HW-G2 first |
| OW-7 | S4 | S8-32, 34, 35, 36: ways past the lock, and a new device number after a replug | exclusive open, own table, release after a close that worked | the updater on a Pi |

Not covered: Windows (S2 and `tests/sdk` test the lock there), real USB adapters, a cable pulled out.
