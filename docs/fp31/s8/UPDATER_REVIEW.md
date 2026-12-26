<!-- SPDX-License-Identifier: MIT -->
# The updater

Session 8, 2026-12-26. Revision `08b389239e9d8e097c8372f0bfbeaf17540edb17`. HOST and SIMULATION: the pinned flasher against a simulated radio. **No radio was written, no port opened.**
Findings in full: [FINDINGS](FINDINGS.md).

## Verdict

**The writing core is good. What surrounds it is not ready for a radio.** Validation, identity, the full read-back and the refusal to call an uncertain write "done" held in every normal order.
NO-GO for a first install with this updater until S8-40, 41, 42, 43, 46, 48 and 50 are closed, and S8-49 on Windows. On a Pi also S8-30, 36, 37, 45 and 47.

## The questions of the assignment

| Question | Answer |
|---|---|
| Can it say DONE without all the evidence? | **Not in a normal order.** The link was cut at every write request and at sampled others, in 4 modes: 76 cases, no false DONE. DONE without a `GET_INFO` answer exists by design for stock and for a package that says so; the person who approves is not told (S8-51). After a clock error the screen can show an **old** DONE over a half-written radio (S8-42) |
| Can an uncertain install permit another routine update? | Normally no: `unresolved_job`. **Yes in three cases:** clock set back (S8-42), damaged journal file (S8-43), another computer (S8-44) |
| Is recovery of the application told apart from recovery of the data flash? | **Yes**, in code, page and text: the data flash is never written and nothing claims to restore it. The Windows window lacks the sentence before "back to stock" |

## State machine

`CREATED → FETCHED → VALIDATED → AUTHORIZED → LEASED → WAIT_POWER → IDENTIFIED → BACKED_UP → WRITING → VERIFYING → WAIT_RESTART → CHECKING → DONE`, and ABORTED, FAILED, UNKNOWN.

| Property | Result |
|---|---|
| The bytes validated are the bytes written | yes: hashed, kept in memory, written from memory |
| Write range | program flash only. Update and recover inside `0xC000`–`0xE7FFF`; stock up to `0xFFFFF`, with the codec slot, by design |
| Wrong radio | chips, calibration hash and boot loader sums before writing; a swap ends the session |
| Point of no return | WRITING is flushed before the first byte; Cancel is refused from there; the lease is confirmed right before |
| Read-back | the whole 1 MiB, boot loader and codec compared |
| Gateway does not come back | does not change the firmware's result, never advises to flash again |
| After the restart | callsign and capabilities only: another radio with the same callsign passes (documented) |

## P1

- **S8-40.** After an interrupted write, a recovery that is cancelled leaves "המכשיר לא נכתב. כבה והדלק אותו, והוא יעלה כרגיל" on the screen, beside "בצע שחזור". The first is false and is the easier one to follow.
- **S8-41.** The port is opened with DTR and RTS raised, and the loader's bytes follow, while the screen starts to say "1. switch the radio off". The flasher's own condition is a radio that is off. It holds for `identify` and
  `config_backup` as well, which look harmless.
- **S8-30.** On a Pi the direct updater does not see the gateway's lock folder. See [SERIAL_OWNERSHIP_REVIEW](SERIAL_OWNERSHIP_REVIEW.md).

## The 17 scenarios

17 functions, 52 cases, with the real gateway application, HTTP and locks; they compare exact facts and image bytes. They are real tests. What they do not see:

| Scenario | Blind spot |
|---|---|
| I-8 | the simulated radio dies with the killed process, so no recovery of a half-written radio follows a kill |
| I-14 | checks that `identify` was accepted, not what it found |
| I-17 | checks that texts are there, not what they say. This is why S8-40 passed |
| all | `GET_INFO` is answered by a function with every capability; a second, independent run with the shipped check through a pseudo-terminal gave DONE, FAILED and UNKNOWN as it should |

Added by this review (`evidence/updater/`): text after an aborted recovery, clock set back, damaged journal, full disk at four stages, two computers, packages that break the agent, window closed while writing,
link cut at every write point, order of port and power-off, measured write ranges.

## Tests

| Suite | Result |
|---|---|
| `tests/fp31_updater` | 232 passed, 2 skipped (no libEGL; old gateway) |
| its window tests, with libEGL | 18 passed |
| `tests/fp31_integration` | 80 passed, none skipped |

**Mutations: 22, 11 caught, 11 survived (S8-46)**, also when all eleven were removed together. The code has all the checks; nothing would notice if one were lost.

## Not checked

A real write or a real interruption, the 180 s target, USB numbers after a replug on real hardware, a power cut on a real file system, `install.sh` and the units (read, not run), the page in a browser.
