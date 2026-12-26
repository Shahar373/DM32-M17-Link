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

S1 `f2aa5b39`: the advice comes from the journal's open installation of that radio. An action that wrote nothing speaks about itself only ("בפעולה הזאת לא נכתב דבר"). `test_advice.py`, 5 cases, all failed before.
Session 8's own experiment, unedited, run by S7: [on candidate 2](s8_own_test_on_08b38923.txt), [after the correction](s8_own_test_after.txt). Every action after the interrupted write now keeps the instruction to recover. The updater, joint and gateway update tests pass on the merged tree.

**Closed on the integration branch by S7's run.** Not in candidate 2. **A firmware write stays blocked** by S8-41, 42, 43, 46, 48, 49 and 50. The journal knows this computer only (S8-44).
