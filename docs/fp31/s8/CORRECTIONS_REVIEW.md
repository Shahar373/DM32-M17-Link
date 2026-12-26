<!-- SPDX-License-Identifier: MIT -->
# Review of the corrections: S8-20, S8-23, S8-30, S8-31, S8-40

Session 8, 2026-12-26. **Reviewed: `545f104f0378913dbfbe2f2f511b1cd94aef088b`, product changes since `08b38923` only.** Nothing else on the branch was reviewed. HOST and SIMULATION; HARDWARE: none.
No file of `core/`, `firmware/` or `host/` changed, so the firmware results of the [review](INDEPENDENT_REVIEW.md) stand.

## Result

| ID | Severity | Session 8 says | Remainder |
|---|---|---|---|
| **S8-20** | P1 | **CLOSED** | S8-53, S8-56 |
| **S8-23** | P2 | **CLOSED** | – |
| **S8-30** | P1 | **CLOSED** | another user's own folder stays open as S8-32 |
| **S8-31** | P1 | **CLOSED for the tools, with `st02.py` excluded in writing** | S8-54, S8-55, S8-56 |
| **S8-40** | P1 | **CLOSED** | S8-57; the false "done" after a clock error stays open as S8-42 |
| **S8-41** | P1 | **OPEN**, nothing was changed | the updater opens no port until it is closed |

The corrections do what they say. Five new points, all P3, none against closing.

**The nine verdicts do not change.** The first install stays NO-GO (S8-41, 42, 43, 46, 48, 50, ST-02). The gateway on the Pi stays NO-GO: S8-20 and S8-30 no longer stand in the way, but the lines at opening
(S8-33), S8-21 and 22 before live use, S8-36, 37, 45 and 47 for the updater there, and the question of what is installed do. **The gateway that runs today has not been corrected by this**; it keeps S8-20 until it is updated.

## What I tried

### S8-20 and S8-23

The project's tests use plain HTTP. The product speaks HTTPS only, so I ran the live class against local TLS servers and a local proxy (`evidence/corrections/tls_probe.py`):

| Case | Says "may have left" | Right? |
|---|---|---|
| certificate not trusted, as in a captive portal; silence, close or a plain page during the handshake; proxy refuses | no, it waits | yes |
| request read, then silence; closed right after the handshake | yes, UNCERTAIN | yes |
| good answer, direct and through a proxy | sent once | yes |

My first experiments, unedited: 5 waiting and 5 delivered afterwards (before: 0); 12 waiting after 15 s (before: 12 uncertain); a page that is not JSON gives UNCERTAIN with an alert (before: stuck).

### S8-30

Two programs on one port: before in both orders, now in none. A user who may not lock in `/run/m17link` is refused before the port is opened. A user of the service's group gets it, and gateway and SDK are then refused.
**Consequence for the operator:** on a Pi the direct updater works only for a user who may write in that folder.

### S8-31

`fw_identify`, `fwval`, `m17_packet_report`, `devdiag`: 0 bytes on a held port (before: 17, 9, 8, 17). `hw_collect` and preflight: by the project's new test. **The kit's `read`: its guard was run, the whole command by reading only.**
I found no further tool that starts the client without the lock.

### S8-40

All four sequences of my experiment now say "אל תדליק את המכשיר להפעלה רגילה" and "בפעולה הזאת לא נכתב דבר". After a verified write that is not confirmed the advice is to check, not to recover.

## New points

### S8-53

**P3. A waiting message can hold the whole Telegram queue for long.** `telegram/service.py` `flush`, session S4.

- **Clock:** a message waits → the computer's clock is set back 2 h → the line returns. Expected: a try within a minute. Observed: nothing is sent, new messages included, for 2 h. The older rule held only the message itself.
- **One chat:** Telegram asks to slow down for an hour in one group. Observed: messages to every other chat wait too. Whether Telegram answers for so long was not checked.
- **Correction:** hold no longer than the longest back-off; hold only the chat for a 429. **Test:** both orders, `evidence/corrections/test_queue.py`. **Blocks:** no.

### S8-54

**P3. `fw_identify` and `hw_collect` no longer start from the Phase 9 kit.** `tools/diagnostics/port_lock.py`; kit made by `make_phase9_kit.sh`, session S7.

- The kit has the SDK in `sdk/python`, the tools look in `host/sdk/python`, and its instructions do not install it. Observed in that layout: `ModuleNotFoundError: m17link`, also for the offline `compare`. Before, they ran.
- It fails safely: no port is opened. A checkout of the repository is not affected.
- **Correction:** look in both places, import only when a port is opened. **Test:** start them from a built kit. **Blocks:** only the use of that kit.

### S8-55

**P3. If a tool is ended from outside, its client keeps the port and the lock is gone.** Every tool that starts RadioFoundry's client, session S7.

- SIGTERM or SIGKILL to `fw_identify` while its client works → another program locks the port → the client left behind wrote 12 more bytes. SIMULATION, with a stand-in client that writes for 6 s. The real requests are short; the kit's full read takes about 25 minutes.
- **Correction:** hand the lock's file descriptor to the client, so that the lock lives as long as it does. **Test:** `evidence/corrections/orphan.py`. **Blocks:** no; never end a read from outside.

### S8-56

**P3. Two of the corrections are not held by their tests.** Sessions S4 and S7.

- The mark "connected" removed for HTTPS only: all 47 Telegram tests pass. With it gone, a lost answer would count as "not sent" and the message would arrive twice. The case called `tls` closes its server first, so it never reaches TLS.
- The kit's `read` without its guard: the 9 tests pass, because they run the guard and not the command.
- **Correction:** a local TLS server as in `tls_probe.py`; `read` against a held port. **Blocks:** no; the code is right today.

### S8-57

**P3. The page still shows "the radio was not written" in English.** `updater/m17link_updater/engine.py:191`, shown by `UpdatePage.tsx` as `error_detail`, session S1.

- Interrupted write → recovery cancelled → small print: `cancelled by the operator; the radio was not written`, under the right Hebrew advice. **Correction:** "this action wrote nothing". **Blocks:** no.

## Tests on `545f104f`

| Suite | Result |
|---|---|
| Telegram, live class and service | 47 passed |
| Gateway, `tests/unit` | 669 passed |
| Gateway, whole suite | **not finished here:** stopped by me after about 145 tests, with **one failure** |
| `tests/fp31_integration` | 91 passed |
| `tests/fp31_updater` and `tests/fp31` | 317 passed, 3 skipped |

The failure was `test_api_hddata_trx.py::test_both_directions_and_the_steps_in_between`, while other work ran on this machine. I did not keep its message, and it passed in all 4 runs of its own afterwards,
one of them under load. **Cause unknown.** It tests HD DATA, which no correction touches. CI has to pass the whole suite before candidate 3.

**Mutations of the corrections: 15. Caught 12.** Survived: two in S8-56, and one in a fallback of the updater's advice that I could not reach in normal use. A first run counted three updater mutations as caught
although a missing folder in my copy had failed them; they were run again with a control.

CI on this commit had not finished when this was written and is **not counted**.

## Not checked

A real network, the real Bot API, a real port, a Pi, the page in a browser; every other finding.
