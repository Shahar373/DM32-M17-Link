<!-- SPDX-License-Identifier: MIT -->
# Drafts of two bench programs

**Not approved, not in the Windows package, never run on a real port.** They wait for Session 8's review and then for the owner's yes. They are kept beside the documents, so the frozen candidate does not change.

| | For | Writes to the radio |
|---|---|---|
| `line_check.py` | the cable's check with the radio as detector ([gates](../GATES_REASSESSMENT.md)) | sends no byte. Holds TXD low once for 200 ms: **that is a PTT press**, so only with TX inhibit on, seen, and on a dummy load |
| `st02_read.py` | ST-02 without a memory write (S8-81) | no memory, flash or setting. Restarts the radio once in `soft_reset` |

**What each cannot show**

- `line_check.py` records commanded states and a person's answers. It measures no voltage. A pulse under about 20 ms is not seen. A restart and sleep of the PC are done by hand after it.
- `st02_read.py` does not see a write of the value that was already there, nor a value changed and put back between two readings (five readings in ten minutes). It prints how much of each range is zero. The first copy is taken after the radio has started, so a write during the start is missed.

**Against `st02.py`:** the report names the radio, its serial number and the image, and results of another radio or image are not added up; codec 049 is enforced; a merged file of the other radio is refused; `engineering` is accepted besides the installed image; the 256-byte settings buffer is watched as a note.

**Still open for the review:** is a change in the free ranges between start and first reading worth a longer watch; is the chip's serial number (`INFO_CHIP`) really unique on these radios (else the calibration page's hash is to be added); are 20 openings per way enough.

## Tests

```bash
M17LINK_DRAFT_TREE=<built tree of 5ea1b0df> M17LINK_DRAFT_RF=<RadioFoundry clone> python -m pytest -q docs/fp31/bench-drafts/tests
```

2026-12-29: 12 passed, against the tree of the installed image. SIMULATION. The pinned debug tool talks to the firmware's own `debuglink_chipreg.c` and `dl_mem.c`; `tests/guard.c` is Session 8's, plus one function for a stray write. Not in CI: the tree is a firmware build.
