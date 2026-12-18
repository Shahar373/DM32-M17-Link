<!-- SPDX-License-Identifier: MIT -->
# Production fix proposal: duplicate positions at a 30 s boundary

Status: **proposal with a working prototype; no production code is changed.** The deterministic S06 test correction
(PR #28, merged) stays. The shared production SDK (`host/sdk/python/m17link/location.py`), the SDR modem and the
Station Map engine are not modified by this proposal. Labels: HOST, SIMULATION (synthetic events, fixed clock).
Background: [LOCATION_DEDUP_WINDOW.md](LOCATION_DEDUP_WINDOW.md).

## 1. The defect, restated

A VD v1 location has no fix time. Its `event_id` is `vd:<CALL>:<message id>:<int(received // 30)>`. Two receivers that
hear one transmission on either side of a 30 s boundary build different ids, and the Station Map stores the second copy
as a new report (`reports` +1, an extra history row; the position is not wrong). The coordinate fallback in
`Engine._check_duplicate` (`dedupe_window_s`, 10 s) runs only when an event has **no** key, and a v1 event with a
message id always has one.

Measured with the prototype (600 seeded straddles, receive-time difference uniform in 0..2 s): the current engine leaks
**17 of 600 (2.8 %)**, matching Δt/30 for a mean Δt of 1 s. The proposal leaks 0.

## 2. The proposal: a bounded sliding window in the engine

Keep the id and every existing key. **Add** one check in `Engine._check_duplicate`, before the key lookup:

> A report is a copy of an earlier one when, for the same station, an entry in that station's recent list has
> **the same message id**, a **different receiver**, the **same payload** (latitude, longitude, altitude) and a
> **receive time within W seconds** (W = `dedupe_window_s`, 10 s).

If so: count it as a duplicate and add its receiver to the merged receivers list, as the key path does today.
Otherwise record it in the station's recent list and carry on exactly as now.

| Property | Value |
|---|---|
| Identity | station id (as the engine already derives it) and VD message id |
| Payload | latitude, longitude, altitude, all equal; any difference means a new report |
| Time | absolute difference of receive times ≤ W, so there is no fixed bucket and no boundary |
| Receivers | must differ. A second report with the same id from the **same** receiver is not a cross-receiver copy (the id key handles it as today) |
| Bound, per station | the last 8 accepted reports (`deque(maxlen=8)`) |
| Bound, total | 4,096 stations, least recently used first. Worst case a few MB; a typical map holds a few dozen stations |
| Persistence | none. The list is a cache; a restart loses at most one W of cover, and the existing database keys still catch same-window copies |
| Cost | one dictionary lookup and at most 8 comparisons per v1 location |

**What it needs.** The check wants the message id as a field, not parsed out of `event_id`. The prototype parses it to
stay test-only. Production should have the adapters (`m17link/location.py` `vd_location_event` and the Station Map's
`adapters/m17.py`) add an optional `message_id` to the event. It is an additive, optional field in
`m17link.location.v1`. Events without it keep the current behavior.

## 3. Legitimate cases it preserves (all are tests)

| Case | Result |
|---|---|
| Same transmission, two receivers, straddling the boundary (Δt 0.1 s) | one position, one duplicate (was two positions) |
| Same transmission, same window | one position, one duplicate (unchanged) |
| A stationary station reporting again: same coordinates, **new message id**, even 2 s later and from the other receiver | every report kept |
| Same message id, **different payload** (a corrupt or reused id) | kept |
| Same message id after more than W (a sender restart) from another receiver | kept |
| Another station with the same message id | kept |
| Three receivers hear one transmission | one position, two duplicates |
| A flood of stations or reports | memory stays within both bounds |

A stationary station is protected by the message id: its reports differ in id even when the coordinates do not.
Without the id in the rule (coordinates only) it would be wrongly dropped, which is why the proposal does not do that.

## 4. What it does not fix

- **Receivers whose clocks differ by more than W** (or a receive delay above W): the copies are not paired. Same as
  today.
- **A message id reused inside W by a sender, with the same payload, heard by two receivers.** Indistinguishable from a
  copy; the cost is one dropped report with no position change (the payload is identical). The id is per sender and
  wraps at 16 bits.
- **v1 locations from a sender with no message id at all:** the existing coordinate fallback applies, unchanged.

## 5. Options compared

| Option | Boundary straddle | Stationary reports | Schema change | Notes |
|---|---|---|---|---|
| Today | leaks about Δt/30 | kept | none | |
| A: also look up the previous window's key | caught, but only for ids built the same way | kept | none | the engine would parse `event_id` |
| B: drop the window from the id | caught | **a reused id inside the seen horizon (1 h) would be dropped** | `event_id` meaning changes for every consumer | rejected |
| C: run the coordinate fallback for keyed events too | caught inside W | **wrongly drops a genuine second report with the same coordinates from another receiver** | none | rejected |
| **This proposal** | caught inside W | kept (message id in the rule) | one optional field | bounded memory |

## 6. Where it would go, and who decides

| Step | Owner | Notes |
|---|---|---|
| `Engine._check_duplicate` and the recent list | `station_map/` | its own tests; the prototype's tests move there |
| optional `message_id` in the event | `host/sdk/python/m17link/location.py` (**shared SDK, not touched here**) and `station_map/.../adapters/m17.py` | needs the SDK's and the SDR session's agreement |
| SDR decoder passes it through | `sdr/` (**not touched**) | it already supplies the id for the key; adding the field is small |
| Rollout | one PR per component, station_map first behind the existing behavior (field absent = old behavior) | |

The decision is the owner's: it changes production deduplication semantics.

## 7. The prototype and its tests

`tests/station_map/test_dedup_sliding_window_proposal.py` defines `SlidingWindowEngine(Engine)` **inside the test
file** and runs every scenario against both the current and the proposed engine (so the table above is the output):

```bash
python -m pytest -q tests/station_map/test_dedup_sliding_window_proposal.py -s
```

16 tests pass. Each scenario asserts the outcome of the current engine and of the proposed one; they differ only in the boundary straddle (and in the Monte Carlo, 2.8 % against 0).
