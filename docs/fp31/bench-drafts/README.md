<!-- SPDX-License-Identifier: MIT -->
# Drafts of two bench programs

**Not approved for a radio, never run on a real port.** Reviewed by Session 8; they wait for the owner's yes. They are kept beside the documents, so the frozen candidate does not change.

| | For | Writes to the radio |
|---|---|---|
| `line_check.py` | the cable's check with the radio as detector ([gates](../GATES_REASSESSMENT.md)) | sends no byte. Holds TXD low once for 200 ms: **that is a PTT press**, so only with TX inhibit on, seen, and on a dummy load |
| `st02_read.py` | ST-02 without a memory write (S8-81) | no memory, flash or setting. Restarts the radio once in `soft_reset` |

**What each cannot show**

- `line_check.py` records commanded states and a person's answers about the **lamp**. It measures no voltage. A pulse under 30 ms is not seen, and is no press. Whether a CH340 under Windows can send the "break" of the second control is not known: if not, it says CANNOT JUDGE.
- `st02_read.py` does not see a write of the value that was already there, nor a value changed and put back between two readings (five readings in ten minutes). A setting the operator stores looks like a stray write in the sector buffer. It prints how much of each range is zero. The first copy is taken after the radio has started, so a write during the start is missed.

**Against `st02.py`:** the report names the radio, its serial number and the image, and results of another radio or image are not added up; codec 049 is enforced; a merged file of the other radio is refused; `engineering` is accepted besides the installed image; the 256-byte settings buffer is watched as a note.

**After Session 8's first review** ([BENCH_DRAFTS_REVIEW](../s8/BENCH_DRAFTS_REVIEW.md): not yet): lamp instead of the screen, "stuck" as its own answer, the maker's CPS, sleep and restart of the PC in the report, CANNOT JUDGE, Windows only (S8-83); a restart that did not happen is no PASS, the warning about storing a setting, `--app` for `engineering` (S8-84). **Second look:** `st02_read.py` is fit; `line_check.py` had one point left, S8-85 (no setting is changed for the tone), corrected and closed: **both are fit for their purpose** (`line_check.py` `5318795a…`, `st02_read.py` `3c21f6b3…`). Both are packed unchanged in the [bench packages](../bench-packages/README.md); neither may be used on a radio without the owner's yes. 20 openings per way are enough for A with the inhibit on, not for the gateway. The serial number is written down in step 4 beside call sign and calibration hash.

## Tests

```bash
M17LINK_DRAFT_TREE=<built tree of 5ea1b0df> M17LINK_DRAFT_RF=<RadioFoundry clone> python -m pytest -q docs/fp31/bench-drafts/tests
```

2026-12-29: 17 passed, against the tree of the installed image. SIMULATION. The pinned debug tool talks to the firmware's own `debuglink_chipreg.c` and `dl_mem.c`; `tests/guard.c` is Session 8's, plus one function for a stray write. Not in CI: the tree is a firmware build.
