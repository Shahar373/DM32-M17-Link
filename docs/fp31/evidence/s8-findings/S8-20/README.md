<!-- SPDX-License-Identifier: MIT -->
# S8-20, as Session 8 wrote it (2026-12-26, 10:34 UTC)

> S8-20, P1, owner S4. Revision 08b389239e9d8e097c8372f0bfbeaf17540edb17; telegram/transport.py is unchanged since 5ea1b0d, so by source the installed gateway has it too (not checked on the Pi).
>
> What: with the live Telegram transport, every outgoing Telegram send that fails during an Internet gap becomes UNCERTAIN after one attempt and is never sent again by itself, also when no byte had left the computer.
>
> Where: gateway/vgw/m17link_vgw/telegram/transport.py:257-261 (maybe_sent = sent or method != "getUpdates"), used in telegram/service.py _send_one (`if e.maybe_sent` -> UNCERTAIN). service.py's own docstring promises back-off for network errors.
>
> Order of events: connection lost (refused / DNS failure) -> radio text arrives for a route chat -> outbox sends -> UNCERTAIN -> connection returns -> nothing is sent.
>
> Expected: QUEUED with back-off when the request was never written; UNCERTAIN only when it may have been.
>
> Observed (HOST, live transport class against a closed port on 127.0.0.1, fake token, no real Telegram): 5 of 5 rows UNCERTAIN, 0 delivered after the server came back; DNS failure -> maybe_sent=True. In a running gateway with only Telegram unreachable, internet_ok stays true and 12 rows went UNCERTAIN in 15 s.
>
> Why the suites are green: MockTransport raises offline errors with maybe_sent=False; the live class is "pragma: no cover" and no test makes a request with it.
>
> Impact: a field message (also a call for help) does not reach the phone after an LTE gap unless the operator presses Retry on each row. The state shown is honest ("uncertain").
>
> Suggested correction: maybe_sent=False for failures before the request is written (gaierror, refused, unreachable, connect timeout). Regression test: the live class against a closed local port, then a server that comes back; and one that reads the request and hangs (must stay UNCERTAIN).
>
> Blocks: no radio step. It should block relying on live Telegram on the Pi.

Session 8's own test comes with its report, on its branch. It is kept apart from the following.

# S7's reproduction, on `08b38923` unchanged (HOST)

**Reproduced.** Own probe: [s7_probe.py](s7_probe.py); output: [s7_probe_on_08b38923.txt](s7_probe_on_08b38923.txt).

| Case | Result |
|---|---|
| connection refused; name not found | 3 of 3 rows `UNCERTAIN`, 0 sent after the way was back. S8's finding |
| request read, then silence or a cut | `UNCERTAIN`: right, and must stay so |
| **S7-5** (S7, new): request read, the answer damaged or cut short | the row stays **`SENDING`** and the exception leaves `flush`. No second send, but no state for the operator either, and no Retry, until the gateway restarts. Expected: `UNCERTAIN` |
| **The suggested correction alone**, simulated on the existing back-off | a gap of 1 minute: sent. **3, 10, 60 minutes: `FAILED`** after the fifth try, about 60 s after the first (`send_attempts` = 5), and nothing is sent |

So the correction also needs a rule for how long a message that surely did not leave keeps waiting, for example until its own expiry. The rule is S4's to propose.
Where the gateway itself sees that the Internet is gone, `flush` waits and uses up no try; the cases above are those where it does not see it, or not yet.

# Correction and closure

S4 `d25106c0` (S8-20) and `024ddf3b` (S7-5, the same as S8-23). Whether a message may be sent again is decided by whether a connection was made. Before that it stays `QUEUED` until its own expiry of 6 h, with pauses of 4 to 60 s;
after that it is `UNCERTAIN` and is never repeated by itself. S7 has read it and repeated the cases on the merged tree.

**Closed on the integration branch.** Not in candidate 2, and not in the gateway that is installed today. No real Telegram was used.

Session 8's own two experiments, unedited: [on candidate 2](s8_own_tests_on_08b38923.txt), [after the correction](s8_own_tests_after.txt). Five of five messages arrive after the gap instead of none. They also show S8-21, which is still open. They record and do not judge: read the lines, not "passed".
