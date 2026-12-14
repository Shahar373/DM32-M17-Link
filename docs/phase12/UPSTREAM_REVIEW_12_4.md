# Upstream review — Phase 12.4

Checked 2026-12-14 with `git ls-remote` and `git fetch` against the public repositories. The pin
(`firmware/upstream.lock`) was **not** changed.

## Where things stand

| | Pinned | Latest seen | Change |
|---|---|---|---|
| RadioFoundry main | `606f3fe3` (#1763) | `8f7eabcc` "Tests: skip the sdrmon floor tests without numpy (#1803)", 2026-12-14 | 21 commits, 250 files, +8733 / −1272 |
| PR 1593 (`pskillen/RadioFoundry` `feat/m17`, also `refs/pull/1593/head`) | `56417e3e` | `56417e3e` | **none** |

The images are built from the PR head with the M17Link overlays. Main matters only through a future rebase of the PR.

## What the 21 main commits are about

DM-36 bring-up (#607); DB25-D features and NAND ID range (#1716, #1621, #1786); MD-9600 VHF low levels (#1830);
MD-UV390 Plus P25/NXDN (#1747); DMR fixes: one-shot calls keep the TG (#1831), AES/privacy RX frame errors (#1750),
HRC late entry (#1785), SCT after a PI header (#1745); scan leaving a stop ends its DMR reply window (#1609); battery
saver with an RX tone (#1432); FM start tone on HR_C7000 radios (#974); roaming survey level (#1798); RF bus timing
(#1779); UI scratch zone (#1789); CPS short header refused (#1790); codeplug hang time and CHIRP airband (#1800,
#1772); tests (#1803, #1812).

DM32-relevant: `boards/dm32/radio_dm32.c` changes only for DM-36 bring-up, and the FM start tone / speaker source
change (#974) touches `boards/dm32` audio routing. Nothing changes how the DM32 reads RSSI or noise: the only RSSI line touched in `core/radio` is roaming's survey
average (#1798).

## Does any of it touch M17 or channel access?

No. The M17 message pipeline and its channel access test (`M17_MSG_RSSI_BUSY_DBM`, the BUSY reason) exist only in
PR 1593; main has no M17 code. The VHF BUSY question (`CSMA_DIAGNOSTICS.md`) is not addressed upstream.

## What an update would cost

- 19 of the files our overlays patch change on main (`Makefile`, `boards/dm32/radio_dm32.c`, `config/features.mk`,
  `core/config.h`, `core/debuglink/debuglink.h`, `core/debuglink/debuglink_view.c`, `core/radio/radio.h`,
  `core/radio/radio_sm.c`, `core/ui/ui_app.c`, `core/ui/ui_menus.c`, `core/ui/ui_nav.h`, `core/ui/ui_screens.c`,
  `core/ui/ui_svc.h`, `docs/build-config.md`, `docs/spec/debuglink.md`, `tests/host/Makefile`,
  `tests/host/sim/ui_sim.c`, `tests/host/sim/ui_sim.h`, `tools/rfoundry_debug.py`).
- PR 1593 does not merge cleanly with the new main: `git merge-tree` reports conflicts in 39 files, `radio_sm.c`
  among them. Rebasing the PR is its author's work; doing it here would mean carrying a private rebase of someone
  else's PR.
- Every overlay would need re-checking, every profile rebuilt, the UI stack gate and the host suites re-run, and the
  hardware baseline (84ef3207…, the image on the operator's radio) would stop being the reference.

## Recommendation

**Do not update the pin now.** Nothing on main fixes a DM32 M17 problem, the PR head has not moved, and the merge
conflicts make any update a rebase project with no benefit to the open questions. Revisit when (a) PR 1593 is
rebased or merged upstream, or (b) a main commit fixes something the operator hits on the DM32. Re-run this review
with:

```
git -C firmware/_work/rf fetch origin main
git -C firmware/_work/rf log --oneline 606f3fe3..origin/main
git -C firmware/_work/rf merge-tree --write-tree --name-only 56417e3e origin/main
git ls-remote https://github.com/pskillen/RadioFoundry refs/heads/feat/m17
```
