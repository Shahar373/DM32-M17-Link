<!-- SPDX-License-Identifier: MIT -->
# Location: four switches

**Decided by the coordinator on 2026-12-26 (S8-22).** Contract C13, `fp31.location-policy` 1. The rules are one module, [`m17link/location_policy.py`](../../host/sdk/python/m17link/location_policy.py), and [vectors](examples/location_policy.json) for programs that cannot import it.

| Switch (Hebrew label) | Field | Without a word | What it decides |
|---|---|---|---|
| הצגת מיקום במכשיר הזה | `local_display` | **on** | Coordinates on this program's own pages: map, station cards, history, replay, the JSON API and the event socket behind them |
| שמירת היסטוריית מיקום | `store_history` | off | A coordinate may be written to disk |
| שיתוף מיקום החוצה, כולל טלגרם | `external_sharing` | off | A coordinate may be sent to a service or a program outside |
| קואורדינטות בדוחות ובקבצים | `export_coordinates` | off | A coordinate may be in a file that a person takes away: CSV, GPX, GeoJSON, HTML report, diagnostics, settings file, backup |

They are independent: none switches another on or off, and every combination is valid.

## Rules

1. **Consent is a person's act.** Only an admin switches on storing, sharing or export, one at a time, each with its own confirmation and an audit entry (who, when, which). An upgrade, a restart, a restored backup, an import, a missing key or a damaged value never switches one on.
2. **They survive a restart**, except external sharing: on the gateway it returns to the configuration file's value, as before, and the page says so. They are kept in `location_policy.json` beside the database, not in it (`load()`, `save()` in the module): a restored or copied database must not bring consent back. If it cannot be written, the change did not happen; if it cannot be read, all four are off.
3. **Storing off:** the newest position of each station is in memory only, and is gone after a restart ("missing", never invented). Nothing on disk holds the coordinate: `positions`, `rc23_reports` (`fields` and `raw`), the HD DATA store, the lab's records, events, logs, `live_locations`. What is not a coordinate is kept: that a report came, its time, signal and battery. A queued Telegram position may wait on disk only when sharing is on, and is emptied when it was sent, refused or expired.
4. **No deletion.** No switch deletes a record, and no upgrade does. What was stored before this rule is not removed by age or by size either (`policy_since`, written once). What is stored after a person switched storing on follows the retention that the page shows beside the switch. Deleting is an act of its own, by a person, with a confirmation.
5. **Old records can still be looked at** when storing is off: that is display. The page says "ההיסטוריה כבויה; יש N נקודות שמורות עד <date>".
6. **Display off:** the pages, the API and the socket carry no coordinate for anybody, admin included. The answer keeps its shape: the fields are `null` and `position_withheld` is `true`. Never "no position".
7. **Export off:** a file that is nothing but coordinates (GPX, GeoJSON) is refused with 409 `location_export_off`. A file with other content is written without them, and says how many were withheld. **Export on** does not include them by itself: the person also asks for it at each export, as in the lab today (`include_positions=true`; choosing GPX or GeoJSON is the asking, they have nothing else). The switch is checked by the server, not by the page.
8. **A station's own switch** (`allow_location`) stays, below the four: off, its position is shown live, and is not stored, shared or exported; what was stored of it before is not shown, as in the lab. It never opens what one of the four closes.
9. **Distance and bearing** from the gateway are a position. They go with the coordinates.
10. **The gateway's own typed position** is the operator's setting: it stays in the configuration, and leaves in a file only under export. Sending it by radio stays under its own settings (GWS1, D1).
11. **Simulated positions** follow the same rules, so that the demonstration shows what a real one would do.

### Backups

- A backup that a person takes away (download, `settings/backup`, `backup --out`) is without coordinates, unless export is on **and** the person asks. It says `contains_coordinates` true or false, and restoring one without them says so before it starts.
- A backup that the computer makes for itself (daily timer, before an update or removal, a copy of a damaged database) is whole: otherwise a rollback would lose the user's records. It stays in the program's own folder with its rights and says `contains_coordinates`. The scripts ask for it by name (`--whole-local`).
- Restoring never switches on storing, sharing or export; the answer names what was on in the backup.

### Upgrade

Storing was on without asking until now. After the upgrade it is off until somebody switches it on, and the first page says it once: what is off, how many points are kept, and where to switch it on. A `sharing_enabled = true` that the operator wrote in the configuration file is an opt-in already, and stays.

## Who does what

| Part | Owner |
|---|---|
| Contract, module, vectors, Home Station, the desktop's HD DATA store (`hddata/`), joint test over all routes, endurance checks | S7 |
| Gateway: configuration, keeping the switches, settings page and its texts, API, socket, Telegram, `rc23_reports`, HD DATA, retention, `backup`, scripts; the Phase 10 gateway (`telemetry` table, its export) | S4 |
| Gateway: `location/`, `fieldtelemetry.py`, `lab/`, map and telemetry pages; Station Map; SDR receiver's session log | S6 by ownership. **Written by S7 on 2026-12-27**, on the integration branch, because S6's session is stopped with its own half unpushed; the coordinator asked for candidate 3 to be completed. S6's four local commits are not in it and were not read |

The gateway keeps one object, `gw.location_policy`, with the current `LocationPolicy`; every other part only asks it.
No database migration: `policy_since` goes into the existing `kv` table, the switches into their file, and schema 7 stays (a rollback to candidate 2 must open the database).

## Accepted when

1. Fresh installation: positions are live on the map; after a restart none is known; a search of all files under the data folder for the coordinate finds nothing.
2. All 16 combinations against every route in the joint test; a route that gives a coordinate and is not in its list fails the test.
3. Upgrade from candidate 2 with stored points: the same number of points after a start, a retention run, all 16 combinations and a restart.
4. Session 8's `test_r_consent`: with the switch off, 0 rows and no coordinate in any answer.
5. A backup with all opt-ins on, restored on a fresh gateway: all three stay off.

## Home Station and HD DATA store (S7, done; HOST and SIMULATION)

- Page: Settings, "מיקום". API: `GET/POST /api/v1/location-policy`; switching on the last three needs an admin and `confirm: true`.
- **Display starts as `[integrations] station_map` says**, which is off without configuration. It was off before, and an upgrade does not show positions to viewers who did not see them. One click on the page switches it on.
- The Home Station sends no position outside. Its third switch is there and kept, and the page says that nothing uses it yet.
- The receiver worker writes its log to disk, so with storing off the coordinate is not in the log. It goes to the page through the heartbeat file, and only when that is on a file system in memory (`/run` on the Raspberry Pi). Elsewhere there is no live position with storing off, and the heartbeat says why.
- `backup` in the station's own folder is whole. `backup --dir` elsewhere is without coordinates; `--include-locations` needs the fourth switch; `--whole-local` is for scripts.
- HD DATA with storing off: a position is in memory until a restart, sent or received. The note that one was here stays, so a repeat is not shown as new. An unfinished transfer of up to 200 bytes is not kept over a restart, because nobody knows yet whether it is a position; it is then sent again.

## Gateway positions, lab, Station Map and SDR receiver (HOST and SIMULATION)

- **Positions:** with storing off the newest one of each station is in memory, with its signal, battery and age, so the map, the station card, Telegram's live location (under its own switch) and the telemetry card work. A repeat is recognised without the disk. There is no track.
- **A station that says no:** its live position is shown; its stored ones are neither shown nor deleted, and the answer says `allow_location: false`, not "no position".
- **Known limits of the gateway:** a copy without coordinates also has its log lines searched, for pairs of decimal degrees as the programs write them. A coordinate in another form that a person or another program put into a log line (three decimals, degrees times 10,000,000) is not recognised. Events that are still in memory when a station says no can be sent once more to a page that reconnects.
- **Lab:** a record that comes while storing is off is written without its coordinate and with its quality (`source: not_stored/valid`), in a form that candidate 2 reads as "no fix". Delivery rates still count it. The map says how many records have no place for this reason. Display off: an empty map that says why. Export off: CSV without coordinates and with `X-Location-Withheld`, GPX refused (409).
- **SDR receiver alone:** `[location] store_history` in its configuration, off by default. Off, the session log says that a report came, not where from; an HD DATA position is one too. `[location] jsonl` names a file for the Station Map and is an opt-in by itself. Under the Home Station its switch decides, not this key.
- **Station Map** is a program of its own with its own switches, which already matched: `history.real_enabled` is off, sharing is off at each start, and an export needs a confirmation every time. New: with history off the **last** position of a real station is not written either. One that was stored before stays in the file. Simulated stations keep their trail by default, unlike rule 11: that is this program's demonstration, and its page says "simulation".
