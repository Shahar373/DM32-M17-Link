<!-- SPDX-License-Identifier: MIT -->
# S6: measurement model, map, RF laboratory, SDR providers

2026-12-24. Everything here is **HOST TESTED on SYNTHETIC or SIMULATED data**. No radio, SDR, RF, Raspberry Pi or field
result. The lab mounts by itself once this branch and S4's extension loader are merged (checked in an isolated merge
with S4 `bd4a6ab`); it is not in any released gateway.

See also [PILOT_PROTOCOL.md](PILOT_PROTOCOL.md), [FIELD_PROTOCOL.md](FIELD_PROTOCOL.md), [PI5_RESOURCES.md](PI5_RESOURCES.md) and [HANDOFF.md](HANDOFF.md).

## Code

| Part | Where |
|---|---|
| Measurement model (`m17link.lab.record` v1) | `host/sdk/python/m17link/telemetry/measure.py` |
| Statistics, export, field plan, synthetic data | `telemetry/{labstats,labexport,fieldplan,labsynth}.py` |
| Position confidence, log reconciliation, report, S5 import | `telemetry/{posassoc,reconcile,report,s5import}.py` |
| Store, service, event recorder | `gateway/vgw/m17link_vgw/lab/` |
| HTTP API (`/api/v1/lab`, `/api/v1/maps/offline`) | `gateway/vgw/m17link_vgw/api/routers/{lab,maps}.py` |
| Hebrew RTL page | `gateway/frontend/src/features/lab/` |
| Passive receiver providers, spectrum | `sdr/m17link_sdr/{provider,spectrum}.py` |
| Preview server, screenshots, examples | `tools/station_map/lab_{preview.py,screens.mjs,examples.py}` |

## Measurement model

A **record** is one observation: experiment, type (`sample`, `voice`, `message`, `position`, `marker`, `recovery`,
`link_state`, `attempt`), UTC, optional monotonic time with its boot id, observer (`A`, `B`, `SDR`), direction (`a_to_b`,
`b_to_a`, `unknown`), device id and callsign, position, metrics, codec, requested and effective mode, delivery, source
and evidence category. A **metric** is `{name, value, unit, kind, direction, source, why}` with `kind` one of
`measured`, `estimated`, `derived`, `unavailable`.

Rules enforced by the code (a record that breaks one is refused):

- `value` is empty exactly when the kind is `unavailable`, and then a reason is given. Missing is never zero.
- `rssi` is `measured` only with a calibrated basis. `ber` exists only from a known-pattern test (`bert`).
- `outbound` values come only from a peer report.
- `attempt` says something was sent; it proves nothing about reception. `words_correct`/`words_total` come only from a
  human listener. Optional `tx_id`, `tx_seq`, `tx_boot` identify one transmission across logs.
- A position is `valid`, `stale` (60 s or older), `unknown_age`, `invalid` or `missing`. Invalid and missing carry
  no coordinates.
- Message delivery uses the C12 states. Only `ACKNOWLEDGED` is delivery. `DELIVERY_UNKNOWN` is shown apart.
- Records are identified by event id: a repeat is a duplicate, the same id with other content is a conflict (the
  first stays), and a late record is kept at its own time and counted.

| Asked for | Field | Available from the radio or gateway today |
|---|---|---|
| identity, direction, time | record fields | yes (identity by callsign; `device_id` when known) |
| position, age, validity, accuracy | `position` | yes, when the radio or D1 source supplies it |
| RSSI | `rssi` | estimated (`rssi_dbm`); absent stays `unavailable` |
| SNR | `snr` | SDR provider only, estimated |
| FER, BER | `fer`, `ber` | **unavailable** (no verified source) |
| CRC failures, sync losses | `crc_fail`, `sync_loss` | **unavailable** from the radio ([request 003](requests/003-radio-counters.md)) |
| frame loss, consecutive loss | `frames_*`, `frame_loss`, `max_consecutive_loss` | frame counts of received calls from `voice.new` when the receiver reports valid ones; longest run **unavailable** live |
| codec, requested and effective mode | record fields | requested mode from configuration; effective only if the source states it |
| delivery, ACK latency | `delivery` | yes, from message states |
| recovery duration | derived or `recovery_time` | derived from a failed attempt to the next success; silence decides nothing |
| provenance | `kind`, `source`, `category` | always |

### Statistics

- Voice frames of one transmission fade together, so each transmission counts as at most one observation (unequal
  lengths reduce the number), with Student's t. Seeded simulations cover at least 93 % for 2 to 100 calls. It assumes
  independent calls of one service probability and says nothing about what all calls share (place, day, antenna).
  Only the intended receiver's record is a delivery; "met" needs 20 calls.
- Ratios of messages use the Wilson interval. `compare` says `better` only when intervals do not overlap and there
  are enough samples; otherwise `no_difference_shown` or `insufficient`.
- Ranges are reported apart for voice, text, position and recovery, only at measured checkpoints. Voice and position
  cannot be `met` on field data unless the number **sent** is declared, because a fully missed transmission leaves no
  record. `field_evidence` is true only when every record is `HARDWARE`.

## Map

- Positions of A and B, routes, last known position, age and stale state, distance and bearing, experiment markers,
  time filter, replay, per-direction colouring of measured points. Measured values are never interpolated.
- Where a value was measured comes from `posassoc`: observed, interpolated, estimated or unlocated, with an
  uncertainty bound; a filter and a limit are on the page ([protocol](FIELD_PROTOCOL.md#position-confidence)).
- Offline: tiles come from installed MBTiles packages. `/api/v1/maps/offline` reports coverage, attribution and
  whether licence terms are recorded (`license` metadata). No tiles are downloaded and no public tile server is
  configured. "Check package" reads the whole file (damage, bad tiles, missing tiles inside the declared bounds and
  zooms). The bundled Natural Earth demonstration package covers the world only to zoom 4 although its metadata states
  world bounds, and states no licence field (its attribution says public domain). An OSM-derived package needs its attribution and ODbL terms recorded by whoever installs it.
- Export: CSV and GPX. Coordinates are **off** by default, follow the station privacy switches, and the dialog states
  what the file will hold. Nothing is sent anywhere.

## External SDR: audit

| Existing | Where | State |
|---|---|---|
| SDRconnect and SoapySDR IQ sources | `sdr/m17link_sdr/sources.py` | used by the receiver |
| Receive-only gateway backend `rsp1b` | `gateway/vgw`, [RSP1B_RX_ONLY](../../../gateway/docs/hardware/RSP1B_RX_ONLY.md) | operator-reported running on the Pi |
| Lend and take back the device | `devlock`, `POST /api/v1/radio/rsp1b/{release,reclaim}` | existing |
| DM32 → RSP1B → Telegram on a PC or Pi | `sdr/docs` | see the hardware validation matrix |
| Level, SNR, frequency offset, spectrum for experiments | **new**: `provider.py`, `spectrum.py` | SYNTHETIC only |

The provider has no transmit method. It offers `synthetic`, `replay` (a recording keeps its own category) and `rsp1b`.
Levels are **dBFS, relative**; SNR is an estimate above the noise floor; frequency offset is a spectral estimate that
includes the receiver's own frequency error. No absolute dBm without calibration evidence (none exists).

```bash
python -m m17link_sdr.provider --provider synthetic --out sdr.jsonl
```

The JSONL is imported with `POST /api/v1/lab/experiments/{id}/records`. `correlate()` pairs SDR and radio records by
UTC; it states a clock offset only when three records agree, else `null`. `record_iq()` writes SigMF with a size limit and never overwrites.

Without SDR software or a device, the provider reports `ProviderUnavailable` and everything else works.

Resources and limits: [PI5_RESOURCES.md](PI5_RESOURCES.md).

## Live recording

The bus listener only queues (at most 2000 records); a thread writes, views read on their own database connection and
are encoded off the event loop, and the page never runs two identical requests at once. A record that finds the queue
full is dropped and counted (`dropped`).

## Log reconciliation

`reconcile.reconcile(records)` turns several logs into one list of transmissions. Matching is by id, else sequence
number with time, else time alone, and only when exactly one candidate fits; otherwise the entry is left ambiguous.
Clock offset and drift of each log are declared, or estimated from id-matched pairs when
at least three and most agree (uncertainty at least 1 s: a constant delay of one path cannot be told from an offset).
Otherwise the log is `insufficient` or `unverified` (time matching then assumes synchronised clocks, and the report
says so); where the pairs show the clocks differ, its times pair nothing. Several receivers of one
transmission count once. See [FIELD_PROTOCOL](FIELD_PROTOCOL.md#logs) for the field sheet.

## Session 5 research (SIMULATED)

Copy `system.csv` and `delivery.csv` from `research/fp31-adaptive-link` (commit `ce51431`,
`research/fp31-adaptive-link/results/`) to `<data>/research/s5/`, and the commit id to a file `COMMIT`. The research tab
shows them apart from any link record. S5's "Codec2 1600" is a research frame format, not the radio's M17 1600, and is
labelled so. No S5 file is changed. The other provenance classes (HOST REPLAY, HARDWARE LAB, FIELD OBSERVATION, HUMAN
LISTENING) have no S5 data to import today.

## Extension points

- **Windows Studio (S2):** import `m17link.telemetry.{measure,labstats,labexport,fieldplan}` (standard library only),
  or call `/api/v1/lab/*`. Import a JSONL file with `measure.from_dict` per line.
- **New receiver:** subclass `MeasurementProvider` (`start`, `stop`, `samples`, optional `spectrum`).
- **New radio counter:** add it to `METRICS` in `measure.py`, then to the recorder and the page's Hebrew catalog.
- **New record source:** produce `m17link.lab.record` JSON. Unknown keys are ignored; a newer version is refused.

## Preview without hardware

```bash
cd gateway/frontend && npx vite build --config src/features/lab/dev/vite.config.ts --outDir /tmp/labdist
```

```bash
python tools/station_map/lab_preview.py --web /tmp/labdist --data /tmp/labdata
```

It serves synthetic data on `127.0.0.1:8499`.

## Evidence

All data SYNTHETIC. The **real** map background is the bundled Natural Earth demonstration package (coastlines,
borders, major roads; not for navigation). The **synthetic** background is a generated test grid
(`tools/station_map/make_tile_fixture.py`), not a map.

| Screen | File |
|---|---|
| Map on the real package, with package check | [1-map-real-tiles](screenshots/1-map-real-tiles.png) |
| Map on the synthetic grid | [1-map-synthetic-tiles](screenshots/1-map-synthetic-tiles.png) |
| Phone, real / synthetic | [real](screenshots/11-phone-real-tiles.png), [synthetic](screenshots/11-phone-synthetic-tiles.png) |
| RSSI B→A, export | [2](screenshots/2-map-rssi-b-to-a.png), [3](screenshots/3-export.png) |
| Graphs, events, comparison | [4](screenshots/4-graphs.png), [5](screenshots/5-events.png), [6](screenshots/6-compare-ranges.png) |
| Report tab, printable report | [7](screenshots/7-report.png), [8](screenshots/8-report-print.png) |
| S5 research, SDR | [9](screenshots/9-research.png), [10](screenshots/10-sdr.png) |
| Inside S4's web shell (isolated merge, simulator) | [desktop](screenshots/s4-shell-desktop.png), [phone](screenshots/s4-shell-phone.png) |

Example data: [examples/](examples/) (regenerate with `python tools/station_map/lab_examples.py`).

## Known limits

- The live recorder has frame counts of received calls only; no CRC or sync counters.
- The lab menu entry shows in the advanced view only.
- Checkpoints are recognised from a marker note typed exactly as `checkpoint 5 km`.
- Both directions are pooled in the range table; keep one experiment per configuration.
- The Hebrew word list is a project list, not a phonetically balanced or standardised test.
- Reconciliation pairs logs by clock when they share no id; transmissions closer than a few seconds can stay ambiguous.
- The position bound assumes the declared speed bound, fix accuracy and clock agreement; none is verified.
