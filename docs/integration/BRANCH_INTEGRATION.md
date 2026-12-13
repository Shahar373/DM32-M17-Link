<!-- SPDX-License-Identifier: MIT -->
# Branch integration (Phase 9, Alpha 0.3 integration candidate)

## Integration branch

The brief preferred `integration/alpha-0.3`. This environment can push only to its assigned branch, so the
integration branch is **`claude/eloquent-meitner-ukhjdw`**. It is the one permanent integration branch of this
cycle. Nothing was merged into the default branch (`claude/stoic-goldberg-go1z0c`) or into `codex/c1a-timing`. No
branch was deleted, no history was rewritten and nothing was force-pushed.

## Sources and order

| Order | Source | Branch | Commit | How it entered |
|---|---|---|---|---|
| 0 | Shared baseline | `codex/c1a-timing` | `8d7c583d748e0b1525234e19468d3091ea6d17a0` | fast-forward from `6ee3c5e` (the default branch head) |
| 1 | Session 2: firmware, DSP, backend | `claude/gracious-curie-y7kgt7` | `95d331022fed5265a42e041a691c1e241298fccb` | merge `11abf2a`, no conflicts |
| 2 | Session 3: radio UI, Hebrew | `claude/radio-ui-hebrew` | `c0814451c065bedc409fd25e3d4b82487dc553ad` | merge `46a0c6f`, 2 files resolved by hand |
| 3 | Session 1: Studio, SDK, DATA ONLY | `claude/nice-ramanujan-2zu5nc` | `aec3eab96553b30608e44cab0581bf9d264f9482` | merge `b6a2fdb`, 1 file resolved by hand |

The recommended order was kept: Session 2 owns the firmware sources the other two build on, Session 3's overlays
stack on Session 2's (0101 is shared), and Session 1 touches the host side almost only.

- `claude/gifted-dirac-wcmwbj` points at the same commit as `claude/radio-ui-hebrew` (`c081445`). It was not merged
  a second time; `git merge-base --is-ancestor` confirms that both are in the integrated history.
- **Session 4 (Raspberry Pi gateway):** no gateway branch exists on the remote (checked at the start and again
  before the final push). Nothing from it is included.
- Every source commit is an ancestor of the integration head (`git merge-base --is-ancestor`), so the original
  branches are fully represented and stay untouched on the remote.
- Open pull requests: only Draft PR #1 (`claude/nice-ramanujan-2zu5nc` → `codex/c1a-timing`). It is left open and
  unchanged.

## Integration commits after the merges

| Commit | What |
|---|---|
| `07bd7bf` | Rename Session 1's `tests/sdk/test_quick_replies.py` to `test_quick_replies_sdk.py`: two test modules with one basename stopped pytest from collecting the merged tree at all |
| `cf80e4e` | S2-B: transaction-safe TX result ownership, TNC status extension v3 |
| `f6ea3d2` | Firmware status fixtures regenerated from the integrated C, with provenance |
| `279cdc3` | 9.4/9.5: message limits, quick reply ids, QR_GET/QR_SET |
| `9c1acf8`, `03368ab` | 9.7: link quality counters halve instead of freezing; duplicate-frame test |
| `4e249b8`, `6347dc8` | 9.6/9.2: host TX state on the radio, `m17link-integration` profile, simulator-code map check |
| `03aadfd` | 9.10: fault campaign determinism tests |
| `2e8e7e7` | 9.11: visual review package |
| `4beb1a3` | 9.12: Windows validation kit, read-only firmware identification |
| later | documentation (this set) and the recorded image hashes |

The exact commit the images and tests refer to is in [PHASE9_STATUS.md](PHASE9_STATUS.md).

## Session 2's unpushed temporary integration

Session 2 had combined its branch with Session 3's locally and reported two fixes from it: the bounded
`m17l_msgr_quick_defaults` and the `m17l_rf_glue.c:306` warning. Both are reproduced permanently: the first in merge
`46a0c6f` (see [CONFLICT_RESOLUTION.md](CONFLICT_RESOLUTION.md), issue 1), the second is present in Session 2's
branch and the integrated build has no warning in any profile ([BUILD_MATRIX.md](BUILD_MATRIX.md)).
