<!-- SPDX-License-Identifier: MIT -->
# S6's corrections: Session 8's own scripts, before and after

SYNTHETIC and SIMULATION. Session 8's scripts from [`docs/fp31/s8/evidence/gateway`](../../../s8/evidence/README.md), unchanged, started by S7 on two checkouts:
**old** = candidate 2 `08b38923`, **new** = the merge of S6 `255c225b`. `C` and `S` in the output stand for the checkout and S7's scratch folder.

| Finding | Script | Old | New |
|---|---|---|---|
| S8-25 interval | `ci_cov` | [covers 65 to 94 % where 95 is claimed](old/ci_cov.txt) | [covers 99.7 to 100 %](new/ci_cov.txt). It is wide on purpose: with 5 calls about ±0.37, with 30 about ±0.16. "Met" needs 20 calls |
| S8-26 counted twice | `lab_repro` | [0.795 of 60](old/lab_repro.txt) | [0.60 of 30](new/lab_repro.txt) |
| S8-27 clock (S6-7) | `s6` | [offset 30.0 s, uncertainty 0](old/s6.txt) | [no offset stated from one message](new/s6.txt); three that agree are needed |
| S8-28 exports | `lab_repro` | [no label, no word about the cut](old/lab_repro.txt) | [SYNTHETIC in the file, `truncated`](new/lab_repro.txt). A station track keeps the callsign as its name and has SIMULATION in the description |
| S8-29 map files (S6-11) | `mbt` | [the check raises](old/mbt.txt) | [a named problem, the file is not served or served without the bad value](new/mbt.txt) |
| S8-29 label of a position without a fix | `lab_repro` | HARDWARE | still HARDWARE **in this script**, which sends the event itself and without a mark. The gateway now sends the mark: `gateway/vgw/m17link_vgw/location/__init__.py`, held by S6's `test_fp31_s6_import_label.py` |

The assumption of the new interval is written in the function: calls are independent. One place, one day and one antenna are not covered by any interval.
