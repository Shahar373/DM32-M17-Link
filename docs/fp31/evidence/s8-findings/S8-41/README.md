<!-- SPDX-License-Identifier: MIT -->
# S8-41, as Session 8 wrote it

From [its report](../../../s8/FINDINGS.md#s8-41) at `a1b15ab5`:

> **P1. The updater opens the port, lines raised, before it asks to switch the radio off**
>
> - **Where:** `updater/m17link_updater/engine.py` `run()` (`port_factory` before `WAIT_POWER`); `tool.py` `serial_port`
> - **Sequence:** start any job but `check`, `identify` too
> - **Expected:** radio confirmed off → open → send
> - **Observed:** PORT OPENED, then "1. switch off"; DTR and RTS true; 11,708 bytes in 120 s to a radio left on. In managed mode the radio is on for certain
> - **Evidence:** SIMULATION, `evidence/updater/p7_port_before_poweroff.py.txt`
> - **Impact:** breaks the flasher's own condition. Whether it keys a transmitter is **not known** (HW-G2)
> - **Correction:** a confirmed "it is off" before opening; both lines inactive if the loader works so
> - **Session:** S1
> - **Regression test:** no open and no byte before the confirmation
> - **Blocks:** **every port opening by the updater: yes**
> - **Checked:** S8 twice

# S7's reproduction (SIMULATION)

**Reproduced on `08b38923` unchanged**, for `identify`: the port is opened, then the operator is asked, then the first byte goes out. The pinned tool's opener raises DTR and RTS.
[Output](before.txt); the probe is the one of [S8-40](../S8-40/s7_probe_updater.py).

**Whether raised lines key a transmitter is not known.** HW-G2 has to measure it on the real cable.

# Correction

S1 `5fbd1621`: `WAIT_POWER` first asks "is the radio off" (`radio_off`). Only "yes" opens the port, for every kind that talks to the boot ROM. No answer, "no" and cancel end the job with nothing opened.
**Closed by S7's run** of Session 8's script on the merged tree: [before and after](../S1-batch/README.md). Open for the hardware session: the lines still go up at opening (HW-G2).
