# Protocol and data-format compatibility

Rule: a format changes only by a new version; readers accept every older version they knew; writers keep writing
the old version until all readers in a release understand the new one.

| Contract | Current | Older accepted | Writers | Readers | Change in Phase 16 |
|---|---|---|---|---|---|
| M17 air interface | spec 2.2.0 | – | radio, core | core, SDR | none |
| VD message protocol | v1 ([M17LINK_VD.md](../protocol/M17LINK_VD.md)) | – | radio messenger, SDK | radio, SDK, SDR, gateway | location format B documented (§1.1), not enabled |
| VD location | v1: 11 bytes `>iihB` | – | radio (sharing ON only), SDK | SDK, SDR, gateway, Station Map adapter | v2 / format B (16 bytes, fix time + source) behind `M17L_VD_LOC_V2` and `[location] format_b`; **off by default**, simulation and host tests only |
| META GNSS | LSF meta, validity bits | – | radio (upstream) | SDR, SDK | kept unchanged |
| `m17link.location.v1` event | v1 | – | SDR runner, gateway contacts, Studio adapter, simulators | Station Map, Home Station | new producers (gateway, Studio `from_contact`); unknown `schema_version` is rejected (s20) |
| SDR session log | `events.jsonl` + `SESSION_END` | logs without `LOCATION` | `m17link_sdr` | Home Station adapter, tools | `LOCATION` event added; `abandon()` leaves no `SESSION_END` (read as interrupted) |
| SDR status file | JSON (IR-5) | absent file → "unknown" | `m17link_sdr run --status-file` | Home Station | new |
| Gateway REST | `/api/v1` | `before=` paging (pre-cursor) | gateway | Home Station, dashboard | `next_cursor`/`cursor`, `confirm-sent`, `location_v1` in contacts, Host/Origin checks |
| Gateway DB | schema v4 | v1–v3 migrate automatically | gateway | gateway | v3 token expiry, v4 `contacts.loc_at`; newer schema refused |
| Home Station DB | schema v2 | v1 migrates automatically | Home Station | Home Station | v2 positions; newer schema refused (s28) |
| Station Map store | store v2 | v1 (dedupe cache dropped on upgrade) | Station Map | Station Map | none |
| KISS + M17L control | KISS v0.1 + ext v1 | – | radio (planned TNC), SDK | SDK, Studio | none |

## Version skew to expect in the field

| Situation | Result |
|---|---|
| New Home Station, old gateway (no cursor, no `location_v1`) | works; paging by `before`; no gateway positions |
| Old Home Station, new gateway | works; ignores new fields |
| Radio with format B on, receiver without `format_b` | location refused (no wrong position); text still delivered |
| Old software opening a newer database | refused with a message; restore a matching backup |
