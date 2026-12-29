<!-- SPDX-License-Identifier: MIT -->
# Evidence of Session 8

HOST, SIMULATION and SYNTHETIC only. Written for the review; not part of the product and not run by CI. No device data, no recordings, no real names.

| Folder | What | Format |
|---|---|---|
| `test_d1_receipts.py`, `test_break_in.py`, `test_permission_inheritance.py` | 66 tests on whole simulated radios. They record what the candidate **does**, faults included, and pass on it | tests |
| `gateway/` | Telegram, consent, lab statistics, maps | `.txt` |
| `cps/` | digest, simulated write, staging, approval token | `.txt` |
| `serial/` | port ownership between real processes on pseudo-terminals | `.txt` |
| `updater/` | updater against a simulated radio | `.txt` |
| `mutations/` | the wrong code that was put in on purpose, with exact texts: [README](mutations/README.md) | `.txt` |
| `corrections/` | for [CORRECTIONS_REVIEW](../CORRECTIONS_REVIEW.md), on `545f104f`: TLS and proxy, the waiting queue, a tool ended from outside, the lock after the correction, mutations. `FIX` = a checkout of it; `tls_probe.py` needs a throw-away certificate `c.pem`, `k.pem` for 127.0.0.1 beside it; `e_closed.py` runs as those of `serial/`. `updater_*`: for [part 2](../CORRECTIONS_REVIEW_2.md), on `9b35bd87`, beside `updater/common.py`, whose `finish()` has to answer `radio_off` | `.txt` |
| `candidate3/` | for [CANDIDATE_3_REVIEW](../CANDIDATE_3_REVIEW.md), on `66282144`: `break_in/` (whole radio and gateway process, S8-62), `port/` (power cut, lock race), `location/`, `lab_storage/` (statistics, clocks, maps, research store), `mutations/` with results. `S8_BASE`, `S8_COPY` = a throw-away checkout of the candidate, `S8_OLD` = one of `08b38923`; the folders `c3a` and `c3b` in two `env.sh` are such checkouts. In `break_in/` a line with `ok: false` and `sent_again: 0` was taken while the link was still down; the `_long` files show the same cases after it was back. `sitecustomize.py` replaces the private speech codec by silence | `.txt` |
| `candidate3_2/` | for [CANDIDATE_3_REVIEW_2](../CANDIDATE_3_REVIEW_2.md), on `bc210b37`: `break_in/` (S8-74, 75; the scripts need `joint_probe.py` of `candidate3/break_in` beside them), `location/`, `lab_storage/`, `mutations/`. A result that names a script which is not here used the one in `candidate3/` | `.txt` |
| `candidate4/` | for [CANDIDATE_4_REVIEW](../CANDIDATE_4_REVIEW.md), on `116966c2` and `3f6d8c5f`: `stream_result/` (S8-77; the operator's key near the end of a call, `probe2.py` with `joint_probe.py` beside it), `radio/` (random streams, S8-78; `test_modem_dry` needs a switch in `tests/fp3/radio_core.c`, described in `result.txt`), `other/` (S8-79), `sdk/` (S8-80), `upgrade/` (FP3's settings record in FP3.1 and back), `mutations/` | `.txt` |
| `gates_a/` | for [GATES_RADIO_A_REVIEW](../GATES_RADIO_A_REVIEW.md), on `83e6afc9` and `5ea1b0df`: `run_st02.py` with `guard.c` (S8-81: ST-02 against the firmware's own memory commands, with a control), `inhibit.py`; `result.txt` also has the image's machine code, the buffers' addresses and `engineering` with FP3's settings | `.txt` |
| `bench_drafts/` | for [BENCH_DRAFTS_REVIEW](../BENCH_DRAFTS_REVIEW.md): `ptt_sweep.c` (which low pulses are a press), `detector.py` (what lamp and screen show), `drafts_probe.py` (gaps of `st02_read.py`) | `.txt` |

The `.txt` files are the scripts as they were run; the ending keeps them out of pytest and lint. Remove it to run them. They hold placeholders for paths: `S8_BASE` (a scratch folder with the environment and the
pinned flasher), `S8_COPY` (a **copy** of the candidate), `S8_WORK`; `cps/h.py` reads the environment variable `S8_ROOT`.

What each folder needs besides that (`C` = the copy of the candidate, core library built):

| Folder | Layout and settings |
|---|---|
| `serial/` | all files in `S8_BASE/r-serial/`, the copy in `S8_BASE/r-serial/copy`, the environment in `S8_BASE/v311`, the flasher in `S8_BASE/rf`. Start: `bash ns.sh e_updir.py`; `e_diag.py --real`; `e_race.py 15`. Every participant is a process of `hold.py`: **a line without HELD or BUSY means that it did not start, and proves nothing**. The three `test_s8_*` run with pytest from the copy's `tests/fp31_integration/`. `test_s8_renumber` needs one change in the copy's `pty_lines/sitecustomize.py`: `startswith(("/dev/pts/", "/dev/m17s8"))`, because its link is not under `/dev/pts`. **`test_s8_powerloss` fails on `08b38923`: that is S8-38** |
| `updater/` | the copy in `S8_BASE/cand`, the scripts in `S8_BASE/r-updater/poc/`. `p12` and `p13` need libEGL and `QT_QPA_PLATFORM=offscreen`; `p16` needs `C/gateway`, `C/gateway/vgw` and `C/tests/fp31_integration/pty_lines` on `PYTHONPATH` |
| `gateway/` | the lab and map scripts start in the folder that holds `copy/`; the tests with pytest, `C/host/sdk/python` on `PYTHONPATH` |
| `cps/` | `S8_ROOT` = the copy, with the prepared firmware tree in it as `fwtree` and a folder `s8/` |

Correction after `a1b15ab5`: `serial/hold.py` was missing from the first version, so the scripts in `serial/` could not be repeated. It was added unchanged. All scripts in `serial/` were then run from these published files, and most of the other folders' too, with the results of the report.

`serial/ns.sh` needs root, and makes its own `/run` and `/tmp` so that nothing of the computer is touched. **Run nothing here with a real port connected.**

## The three tests

Needs a prepared firmware tree of the candidate, the core library and `tests/fp3/build_radio.sh` for `m17link-dedicated`:

```bash
export M17LINK_FW_TREE=<tree>/firmware/_work/pr M17LINK_LIB=<build>/core/libm17link.so M17LINK_RADIO_LIB=<out>/libradio.so
```

```bash
PYTHONPATH=<candidate>/host/sdk/python:<candidate>/hddata python -m pytest -q docs/fp31/s8/evidence -p no:cacheprovider
```
