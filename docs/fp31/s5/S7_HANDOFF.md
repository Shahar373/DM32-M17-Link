<!-- SPDX-License-Identifier: MIT -->
# Optional hand-off to S7: S5 as isolated research

2026-12-25. For S7, only if the coordinator wants the research in `integration/field-preview-3.1`. **Nothing here waits for it**, and nothing here approves a codec, a receiver or a controller for production.

## What would be merged

| | |
|---|---|
| Branch | `research/fp31-adaptive-link`, from `d3c3c1765c9409cd538b83d01c34d2c4c1d8a334` |
| Checked state | `5717b79a990b26d0aa73198cd71162886b280f7b`: `ci` and `fp31-s5-adaptive` green. After it only the owner's guide, its Windows check and this page were added |
| Paths | `research/fp31-adaptive-link/**`, `docs/fp31/s5/**`, `.github/workflows/fp31-s5-*.yml`. All new files, none outside S5 |
| Conflicts | none against `integration/field-preview-3.1` at `1c8de324348cfca8ef98d4425190a84a61651487` (`git merge-tree`, 2026-12-25) |
| Place in the order | last, as [INTEGRATION_PLAN.md](../INTEGRATION_PLAN.md) has it |

## What must stay true after a merge

1. Nothing in `firmware/`, `core/`, `gateway/`, `studio/`, `host/`, `sdr/` or `station_map/` imports, builds or packages anything under `research/fp31-adaptive-link/`. The C files there are a study on a computer, not a firmware module.
2. No build profile, menu entry, capability bit or contract value is added for Codec2 1600 long range, MBE 2400, robust data, recognition or adaptive switching. `auto` in C10 stays reserved.
3. The Audio Lab is a tool for listeners. It is not part of a Gateway, Studio or release package. It fetches the codec sources to the user's computer; built libraries, sources, recordings and results never enter Git (the repository is public).
4. Phase A's and Phase B's results stay as they are, negative ones included.

## State of each piece

| Piece | Evidence | State |
|---|---|---|
| Automatic codec switching | SIMULATION: no tested controller passes AR-2 and AR-3 | **rejected as tested**; not for production |
| Long-range voice, MBE 2400 or Codec2 1600 | SIMULATION for the link, HOST for the codec | waits for human listening; MBE 2400 also for the patent review and DM32 timing |
| Mode recognition, with the tighter opening limit | SIMULATION | bench prototype at most, after a decision |
| Fallback to text and position | SIMULATION | an offer to the user, never automatic; waits |
| Robust data with blind acquisition | SIMULATION, floating point | DM32 cost unknown; waits |
| Audio Lab | HOST; Windows and Linux in CI, not yet run by the owner on their own computer | ready for the pilot |

## To check after a merge

```bash
python tools/fp31/check_ownership.py --session S5 --base d3c3c1765c9409cd538b83d01c34d2c4c1d8a334
```

```bash
python -m pytest -q research/fp31-adaptive-link/tests
```

The first one is for the S5 branch before the merge. The tests that need the prepared firmware tree skip without it. The two S5 workflows run on pushes to the research branch only, so they do not run on the integration branch.

## Requests to S7

None. If nothing is merged now, the branch stays as the record.

## Status

**Paused.** The next input is the owner's listening pilot ([guide in Hebrew](../../../research/fp31-adaptive-link/audiolab/README_HE.md)). It is one listener: it can stop a candidate or justify the formal word test, and cannot approve one.
No new simulation campaign starts before that.
