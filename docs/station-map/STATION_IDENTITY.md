# Station identity: one station, one marker

Phase 13A · Session 2 · code: `station_map/m17link_station_map/identity.py`, `engine.py` (`_check_duplicate`,
`_apply_position`, `merge_station`) · tests: `tests/station_map/test_identity_dedupe.py`

## 1. The rule

A station is identified by its **station id**, never by the channel, frequency, talkgroup or receiver that heard
it. However many receivers, channels or protocols report a station, it has exactly **one** record, one list row
and one marker. Receivers and channels are attributes of the station (shown in its details panel with their
last-heard times), not part of its identity.

| Input | Station id |
|---|---|
| `station_id` given | that id, trimmed and upper-cased (`m17:sim-a01` → `M17:SIM-A01`) |
| only `callsign` | `M17:<CALLSIGN>`; the callsign is trimmed and upper-cased first (` sim-a01 ` → `M17:SIM-A01`) |
| neither | rejected (`identity_missing`) |

A producer that knows a stable hardware identity (for example a radio serial or a key fingerprint) should send
it as `station_id`; the callsign is then only a label that can change (the details panel keeps the last 10
callsigns used by that id).

## 2. Regression tests (each one is a scenario that once produces two markers in naive designs)

| Test | Scenario | Expected |
|---|---|---|
| `test_channel_change_updates_the_same_marker` | the same station on SIM-CH1, then SIM-CH2 | one station; both channels listed; position updated |
| `test_receiver_change_updates_the_same_marker` | heard by rx-north, then rx-south | one station; both receivers listed |
| `test_snapshot_has_one_entry_per_station_across_many_channels` | 5 stations over 7 channels and 3 receivers, 50 reports | exactly 5 entries |
| `test_callsign_case_and_whitespace_map_to_one_station` | `sim-a01`, `SIM-A01 `, `Sim-A01` | one station |
| `test_explicit_station_id_is_independent_of_callsign_change` | same `station_id`, new callsign | one station; old callsign in history |
| `test_multi_receiver_duplicate_is_merged` | same `event_id` from two receivers | one position, the second counted as duplicate, both receivers credited |
| `test_duplicate_without_any_identifier_from_two_receivers` | no id, no sequence, no fix time; same coordinates from two receivers within 10 s | one position |
| `test_duplicate_detected_after_restart` | duplicate arrives after the map restarted | still a duplicate (keys persisted) |
| `test_out_of_order_never_moves_marker_back` | a fix older than the shown one arrives later | stored in history as late, marker stays |
| `test_radio_reboot_sequence_reset_is_not_a_duplicate` | sequence restarts at 0 with a new `boot_id` | accepted |
| `test_restarted_simulator_is_not_taken_for_duplicates` (`test_simulation.py`) | the map and its simulator restart | new reports are not swallowed by old dedupe keys |
| `test_merge_station_identity_change` | operator merges an old id into a new one | one marker; the old id becomes an alias |
| UI: `web/app.js` keeps markers in a `Map` keyed by station id | 500-station scenario with channel and receiver changes | marker count = station count (checked in the browser by `tools/station_map/ui_check.js`, see PERFORMANCE.md) |

## 3. Duplicates

One transmission heard by three receivers is three reports. The engine derives **dedupe keys** per report:

1. `id:<station>:<event_id>` if the producer sent an `event_id`;
2. `seq:<station>:<boot_id>:<sequence>` if it sent a sequence (the `boot_id` scopes it, so a radio reboot
   that restarts the counter is not mistaken for a duplicate);
3. `fix:<station>:<fix time to 1 ms>:<lat to 1e-6>:<lon to 1e-6>` if it has a usable position with a real fix
   time (not one derived from `position_age_s`, which is not exact across receivers).

If any key was seen in the last hour, the report is a **duplicate**: it adds its receiver to the receivers
that heard the original and is otherwise ignored. Keys are kept in the `seen` table as 16-byte BLAKE2b hashes
(so they survive a restart, at about 94 bytes per key on disk). The engine also keeps the keys of the last
2 minutes (at most 20,000) in memory, so most duplicates are found without a query, and asks the database for
anything older; memory therefore does not grow with the event rate (an earlier version kept one hour in memory
and grew by ~40 MB in 30 minutes at 100 stations, see PERFORMANCE.md).

A report with **no key at all** (for example today's VD type 2 location, which has no fix time and no
sequence) is a duplicate only when the previous report of that station had *the same coordinates*, came from a
*different* receiver and arrived within `dedupe_window_s` (default 10 s). Two reports from the *same*
receiver are never merged that way: a stationary radio that sends the same position twice is two reports.

## 4. Order, delay and time

* The marker always shows the position with the **latest fix time** (or receive time when the fix time is
  unknown). A delayed or out-of-order report with an older time is stored in history with a `late` flag and
  counted, but never moves the marker back.
* Delayed reports keep their real age: a fix from 5 minutes ago that arrives now is shown as **Stale**, not
  Current.
* A fix time more than 120 s after the receive time is not trusted (the radio's clock is wrong) and the
  receive time is used, with "fix time unknown".
* Last heard, position received, fix time and GPS state are separate fields (see
  [LOCATION_SCHEMA.md](LOCATION_SCHEMA.md) §3), so a station that is heard without a fix keeps its last
  position, greyed, with its true age.

## 5. Identity changes

If a radio changes its `station_id` (new hardware, a re-flash that changes the derived id, a callsign change
without a stable id), the map cannot know that the two ids are the same station and shows two. It does not
guess. The operator can **merge** them (details panel → *Merge into…*, or
`POST /api/v1/stations/merge {"old": …, "new": …}`): the old id becomes an alias of the new one, its
receivers, channels and callsign history are folded in, the newer position wins, and future reports
under the old id land on the new station. Aliases are stored and survive a restart; alias cycles are refused.

## 6. Simulated stations

Simulated stations carry `simulation: true`. The built-in simulator uses its own callsigns (`SIM-A01…`,
`SIM-0001…`) and the source `simulator`, which is accepted only together with `simulation: true` (and only
while simulation is allowed in the configuration), so simulated data can never pose as real.

A station is **real or simulated for life**: the flag is fixed when the station is first heard. A later report
for the same id with the other flag is rejected (`simulation_mismatch`), and the operator cannot merge a
simulated station into a real one or the reverse. So simulated reports can never move a real station's
marker, and *Clear simulation* (which deletes every simulated station and its history) can never delete a real
one. Tests: `test_simulated_reports_cannot_take_over_a_real_station`,
`test_real_reports_cannot_land_on_a_simulated_station` (`test_privacy_sources.py`).
