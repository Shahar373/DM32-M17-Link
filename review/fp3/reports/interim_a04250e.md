# Interim evidence on integration `a04250e` (superseded: the firmware changes once more for K19)

Not a release verdict. HOST, SIMULATION, SYNTHETIC and BUILD only. `RELEASE_READINESS.md` still describes earlier commits; the final
one is written against the frozen candidate.

* CI on `a04250e`: ci, gateway-ci, sdr-modem, datavoice, hddata, fp3-kit all success.
* Review suites: combined 54 passed; fw_host + integration 111 passed, 9 skipped, 11 xfail; storage 30 passed, 11 xfail; HD data set
  57 passed, 8 xfail; gateway set 89 passed, 19 xfail; TX 59 passed, 1 xfail; kit 12 passed (kit e0b309d).
* Project suites: hddata 313; gateway 105; fp3 173 (3 skipped); sdk 548 (5 skipped); datavoice 162 (1 skipped); preview 192; gateway
  unit 568; other gateway 426 (12 skipped); fp3_kit 152 (the integration's copy at a04250e) and 154 (kit a772f42).
* Two fresh trees, one image each, preflight and stack gate passed:
  * `m17link-fp3-full`  `60a7f89787035922ddeb091de8da7e46a187ce27c77222a0cdf5bde96ba6c1fd` (RAM 83.84%)
  * `m17link-fp3-hd-lab` `4faff7e48bd5c12ba3c5eca6dab7020ab764efe6b157735a29409a1b0a7d60f4` (RAM 82.12%)
* Not run: the kit simulation on these images (they are not the final ones).

## Frozen candidate `b5daad2` / `bf63011`, `2c76e4e` (withdrawn: the source changes once more)

* `tests/fp3` did not compile with overlay 2210 (reported; fixed by the integration session). With the two-line fix in a scratch copy: 173
  passed, 3 skipped. A second failure in `tests/host check-run`, found by the integration session, changes the overlay again.
* `owner_build.sh` on `2c76e4e` with a local trial pin (never pushed): two equal builds (`aec85bf3…685c`, the integration session's hash),
  packing, simulated install and rollback, unpack. It needs `source_branch`, `must_contain.bidirectional` and a `PINNED` release manifest.
* A `BUILT` pin gives an `UNVERIFIED` kit, which makes no merged image for a real radio. Installing needs `APPROVED`: every
  verification entry `PASS` with evidence and the owner's own approval (`docs/fp3-kit/PACKAGING.md` step 5).
