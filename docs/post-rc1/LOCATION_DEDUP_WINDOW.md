<!-- SPDX-License-Identifier: MIT -->
# Location deduplication across a 30 s window boundary

Status: investigation (HOST, SIMULATION). No production code is changed. The fix in this branch is test-only.

## Summary

A VD v1 location carries no fix time. Its `event_id` is built from the receive time:

```
vd:<CALLSIGN>:<message_id>:<int(received_time // 30)>
```

It is built in two places with the same rule:

| File | Function |
|---|---|
| `host/sdk/python/m17link/location.py` | `vd_location_event` (used by the SDR decoder) |
| `station_map/m17link_station_map/adapters/m17.py` | `vd_location_event` (Station Map adapter) |

Two receivers that hear one transmission agree on the id only if both receive times fall in the same 30 s window.
If a window boundary falls between them, the ids differ, and the Station Map counts the second copy as a new report.

## The CI failure

`tests/system/test_phase16_e2e.py::test_s06_duplicate_reception_through_two_receivers` failed on PR #26 (run
50093302018): `['position', 'position'] != ['position', 'duplicate']`. PR #26 does not touch that code. The test
ran the two simulated receivers one after the other on the wall clock, so it failed whenever a 30 s boundary fell
between them.

Reproduced deterministically by pinning the decoder clock (HOST, SIMULATION):

| Receiver A time | Receiver B time | Map outcome |
|---|---|---|
| boundary − 0.05 s | boundary + 0.05 s | `position`, `position` (the second copy is not caught) |
| boundary + 10.0 s | boundary + 10.1 s | `position`, `duplicate` (expected) |

## Test fix

The test now pins `m17link_sdr.decoder`'s clock with `monkeypatch`. Receiver A hears the transmission at a fixed time
10 s into a window and receiver B 0.25 s later. The assertions are unchanged: one position, the second receiver's
copy flagged as a duplicate, and the Home Station keeps both SMS copies with one marked as a repeat.

## Can this happen in production?

Yes. The condition is not test-specific.

| Question | Answer |
|---|---|
| Who is exposed | VD v1 locations (no fix time, no sequence) heard by two or more receivers feeding one Station Map. A v2 location with a fix time also gets a `fix:` key, which does not depend on receive time, so it is caught. |
| How often | About Δt / 30 of such transmissions, where Δt is the difference between the receivers' receive times: decode latency plus clock offset between the hosts. Δt = 0.1 s gives about 0.3 %. Δt = 1 s gives about 3 %. With Δt ≥ 30 s (a host without a synchronized clock) the ids always differ. |
| What the user sees | The same coordinates recorded twice for one station: `reports` +1, one extra history row, and the receivers list is not merged. The position itself is not wrong. |
| Why the fallback does not catch it | `engine._check_duplicate` compares coordinates from different receivers inside `dedupe_window_s` (10 s) only when an event has no key at all. A v1 event with a message id has an `id:` key, so the fallback is skipped. |
| Opposite risk | A sender that reuses a message id inside one window has its second, genuine report dropped as a duplicate. With per-sender ids this needs a wrap inside 30 s and is unlikely. |

## Options (owner decision; not implemented)

None of these is applied, because each changes production deduplication semantics.

| Option | Change | Effect |
|---|---|---|
| A | The engine also looks up the key for the previous window (`floor(t/30) − 1`) for `vd:` ids | Catches a boundary straddle up to 30 s. Same event schema. Needs the engine to parse the id. |
| B | Build the id without the window and rely on the engine's seen-key horizon | Simpler id. Changes the meaning of `event_id` for every consumer. |
| C | Also run the coordinate fallback when keyed events from different receivers disagree | Catches the straddle inside `dedupe_window_s`. Keeps ids as they are. |

Recommendation: C, or A, in `station_map/` with its own tests, in a separate PR approved by the owner. Do not
change `sdr/` or the SDK id format without coordinating with their sessions.
