<!-- SPDX-License-Identifier: MIT -->
# S8-40, as Session 8 wrote it

From [its report](../../../s8/FINDINGS.md#s8-40) at `a1b15ab5`:

> **P1. "The radio was not written, it will start as usual", on a half-written radio**
>
> - **Where:** `updater/m17link_updater/view.py` `recovery`; `texts_he.py:12, 93`; shown in `qtui.py` and `UpdatePage.tsx`
> - **Sequence:** write interrupted → a recovery is cancelled before writing, or an update refused, or `check` through the API
> - **Expected:** "recover, do not start as usual" stays
> - **Observed:** "המכשיר לא נכתב. כבה והדלק אותו, והוא יעלה כרגיל" beside "בצע שחזור"
> - **Evidence:** SIMULATION, `evidence/updater/p1_text_after_aborted_recover.py.txt`
> - **Impact:** the operator starts a damaged program. The gate itself holds: a routine update is refused
> - **Correction:** advice from `journal.unresolved()`; ABORTED says "this action wrote nothing"
> - **Session:** S1
> - **Regression test:** no ABORTED job over an unresolved one shows the text
> - **Blocks:** **firmware writing: yes**
> - **Checked:** S8 twice

# S7's reproduction (SIMULATION)

**Reproduced on `08b38923` unchanged.** After a write that lost its power, the radio is half written and the journal says so. The advice on the screen after the next action:

| Next action | Advice | |
|---|---|---|
| recovery, cancelled at the power question | "המכשיר לא נכתב. כבה והדלק אותו, והוא יעלה כרגיל." | **wrong** |
| routine update, refused | the same | **wrong** |
| recovery, cable lost before writing | to stop and change the cable | does not name the open recovery |

Own probe: [s7_probe_updater.py](s7_probe_updater.py) (also for S8-41), [output](before.txt).

# Correction

With S1. **Open.** Until it is closed: no firmware write with this updater.
