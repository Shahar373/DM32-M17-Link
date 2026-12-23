# FP3 independent review

[RELEASE_READINESS.md](RELEASE_READINESS.md) is the report. Everything of the review is in this folder; no other file of the repository is changed.

| Path | What |
|---|---|
| `REVISIONS` | the reviewed commits |
| `reports/` | details for the gateway, the firmware's host side, and storage and installation |
| `tests/` | the review's tests, HOST, SIMULATION, SYNTHETIC or BUILD. None opens a port, transmits, or reaches a network service |
| `setup.sh` | worktrees of the reviewed commits in `_wt/` (ignored by git), and what must be built in them |
| `tools/measure_tx_and_hd.sh` | memory of an image with a transmitter and HD, which nobody may install |

```sh
review/fp3/setup.sh --firmware          # --build for the linked images too; without an option: worktrees only
cd review/fp3 && python -m pytest --rootdir=. --confcutdir=. -p no:cacheprovider -q -rxs tests
```

Needs Python 3.11 or later with pytest, numpy and the gateway's requirements, cmake, gcc, and for `tests/libc` `gcc-arm-linux-gnueabi libc6-dev-armel-cross qemu-user`. A test skips and
says so when its tree or image is missing. `FP3_MODEM_SEEDS`, `FP3_PTT_SEEDS`: more or fewer random runs.

**A test with `finding("ID")` describes the right behaviour and is expected to fail.** When the defect is repaired it reports XPASS and the run turns red: then close the finding.

**To run the review on a later commit** (the bidirectional branch, when it has firmware): put its commit into the `hdlab` line of `REVISIONS`, run `setup.sh --clean`, then `setup.sh --build`.
Expected to change there: `test_the_laboratory_image_cannot_key`, `test_the_bidirectional_branch_has_no_firmware_yet` and the findings that were repaired. Anything else is news.
