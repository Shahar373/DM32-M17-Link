# FP3 independent review

[RELEASE_READINESS.md](RELEASE_READINESS.md) is the report. Everything of the review is in this folder; no other file of the repository is changed.

| Path | What |
|---|---|
| `REVISIONS` | the reviewed commits |
| `reports/` | details for the gateway, the firmware's host side, and storage and installation |
| `tests/` | the review's tests, HOST, SIMULATION, SYNTHETIC or BUILD. None opens a port, transmits, or reaches a network service |
| `setup.sh` | worktrees of the reviewed commits in `_wt/` (ignored by git), and what must be built in them |

```sh
review/fp3/setup.sh --firmware          # --build for the linked images too; without an option: worktrees only
cd review/fp3 && python -m pytest --rootdir=. --confcutdir=. -p no:cacheprovider -q -rxs tests
```

Needs Python 3.11 or later with pytest, numpy and the gateway's requirements, cmake, gcc, and for `tests/libc` `gcc-arm-linux-gnueabi libc6-dev-armel-cross qemu-user`. A test skips and
says so when its tree or image is missing. `FP3_MODEM_SEEDS`, `FP3_PTT_SEEDS`, `FP3_FULL_SEEDS`: more or fewer random runs.

**A test with `finding("ID")` describes the right behaviour and is expected to fail.** When the defect is repaired it reports XPASS and the run turns red: then close the finding.

`finding("ID", on=("base",))`: only the named commits still have the defect. On every other one the same test must pass, so a repaired finding stays guarded.

`tests/combined` runs the production Gateway on the simulated serial line of the real radio code. Its tree `cand` is a merge of `fulldx` and `gw` that `setup.sh` makes in `_wt/` only; it settles a conflict in `docs/`, or in `hddata/m17link_hd/` when the Gateway's copy is the pinned one, with the firmware's text, and stops at any other. When an official candidate exists, use its commit
for both lines. One scenario alone: `python tests/combined/gateway_radio.py _wt/cand <empty folder> live_stops`. These runs are in real time and take about six minutes, in one process.

**To run the review on a later commit**: put it into its line of `REVISIONS`, run `setup.sh --clean`, then `setup.sh --build`. Findings that were repaired report XPASS. Any other failure is news.

`tests/kit` needs RadioFoundry with commit `a8941a69` as well: fetch it into any clone and name that in `FP3_RF`. `tests/kit/real_image.py` is run by hand on a clean double build.
