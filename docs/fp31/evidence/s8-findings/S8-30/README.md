<!-- SPDX-License-Identifier: MIT -->
# S8-30, as Session 8 wrote it

From [its report](../../../s8/FINDINGS.md#s8-30) at `a1b15ab5`:

> **P1. The direct updater does not lock the gateway's folder for an ordinary user**
>
> - **Where:** `updater/m17link_updater/lease.py:39-44`, `LocalLease`
> - **Sequence:** Pi with `/run/m17link`; user without `M17LINK_RUN_DIR` updates directly → an SDK program of the service's user opens the port
> - **Expected:** refused
> - **Observed:** both hold it; the cable got `KISS\nSTUB\n`. Against the gateway itself only the exclusive open helps, after opening
> - **Evidence:** SIMULATION, `evidence/serial/e_updir.py.txt`
> - **Impact:** foreign bytes in a firmware write
> - **Correction:** `portlock.known_dirs()`
> - **Session:** S1
> - **Regression test:** `LocalLease()` without arguments, another user → refused
> - **Blocks:** **direct updates on a Pi: yes.** Not a PC without a gateway
> - **Checked:** S8 twice

# S7's reproduction (SIMULATION)

**Reproduced on `08b38923` unchanged**, with real processes, a root-made `/run/m17link` and a pseudo-terminal as the cable. In both orders both programs held the port.
Own probe: [s7_probe.py](s7_probe.py) (also for S8-31), [before](before.txt).

# Correction and closure

S1 `05f12e28`: a direct update locks in every folder that `portlock.known_dirs()` names, asked again at each start. A folder that it cannot lock stops it before the port is opened.
On the merged tree the second program is refused in both orders: [after](after.txt). The joint test now starts the updater as the product does (`690ae189`); with S1's old code 7 of its cases fail.

**Closed on the integration branch by S7's run.** Not in candidate 2. Folder and group rights on a real Pi are not tested.

Session 8's own experiment, unedited, run by S7: [on candidate 2](s8_own_test_on_08b38923.txt), [after the correction](s8_own_test_after.txt). Before: two programs on the port in both orders, the cable got `KISS STUB`. After: the updater is refused before it opens.
(The printed remark "refused by the tty flock AFTER opening" is a fixed text of the script; the line above it shows the real reason.)

The price: where a gateway's folder exists and the user may not lock in it, a direct update does not start. That is wanted.
