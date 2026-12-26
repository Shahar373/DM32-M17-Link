<!-- SPDX-License-Identifier: MIT -->
# S8-31, as Session 8 wrote it

From [its report](../../../s8/FINDINGS.md#s8-31) at `a1b15ab5`:

> **P1. "Read-only" tools write to a port that another program holds**
>
> - **Where:** `tools/diagnostics/fw_identify.py:75`, `hw_collect.py:138`, `m17_packet_report.py:98`; `tools/device-diagnostics/devdiag.py:688`; `tools/firmware-validation/fwval.py:318`; `tools/fp3-kit/kit/fp3_kit.py:407`; `st02.py:243`
> - **Sequence:** a program holds lock and port → run the tool
> - **Expected:** refused, 0 bytes
> - **Observed:** 17, 9, 8 and 17 bytes written (four tools run; the kit, `hw_collect` and ST-02 by reading)
> - **Evidence:** SIMULATION, `evidence/serial/e_diag.py.txt`
> - **Impact:** an inspection disturbs a session or a write, on the wire shared with PTT
> - **Correction:** `hold_port` around the client
> - **Session:** S7
> - **Regression test:** every tool against a held port, 0 bytes
> - **Blocks:** **on the Pi: yes.** On a PC: no
> - **Checked:** S8 twice

# S7's reproduction (SIMULATION)

**Reproduced on `08b38923` unchanged.** Every tool that was run wrote into a port that another program held: [before](before.txt). The probe is the one of [S8-30](../S8-30/s7_probe.py).
One more tool had the fault and is not in Session 8's list: `tools/preflight/m17link_preflight.py`.

# Correction and closure

`dec0bd7e` (S7): the tools hold the port through `hold_port` before the client opens it. Held: nothing is written, exit code 2 or "BLOCKED", with the holder's name. Free: as before. [After](after.txt).
Test: `tests/fp31_integration/test_diagnostic_tools.py`, 9 of 9 fail on candidate 2 and pass now. One of them finds a new tool that opens the port without the lock.

**`st02.py` is not corrected, on purpose.** It is accepted by its reviewed SHA-256 only. It is **excluded in writing**: only on a PC without a gateway, with the cable moved there ([OW-5](../../../OWNERSHIP_REVIEW.md), X-23).

**Closed on the integration branch by S7's run, except `st02.py`.** Not in candidate 2: with that source, use no diagnostic tool on the Pi.

Session 8's own experiment, unedited, run by S7: [on candidate 2](s8_own_test_on_08b38923.txt), [after the correction](s8_own_test_after.txt). Before: 17, 9, 8 and 17 bytes, the same as in its report. After: 0. It covers four of the tools; `hw_collect`, the preflight and the kit are covered by S7's test.
