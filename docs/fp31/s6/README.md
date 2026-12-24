<!-- SPDX-License-Identifier: MIT -->
# S6: measurement model, map, RF laboratory, SDR providers

2026-12-24. Everything here is **HOST TESTED on SYNTHETIC or SIMULATED data**. No radio, SDR, RF or field result.
The web page and API are **not reachable in the running gateway** until S4 applies
[request 001](requests/001-mount-lab-api.md) and [request 002](requests/002-web-shell-route.md).

See also [FIELD_PROTOCOL.md](FIELD_PROTOCOL.md) and [HANDOFF.md](HANDOFF.md).

## Code

| Part | Where |
|---|---|
| Measurement model (`m17link.lab.record` v1) | `host/sdk/python/m17link/telemetry/measure.py` |
| Statistics, export, field plan, synthetic data | `telemetry/{labstats,labexport,fieldplan,labsynth}.py` |
| Store, service, event recorder | `gateway/vgw/m17link_vgw/lab/` |
| HTTP API (`/api/v1/lab`, `/api/v1/maps/offline`) | `gateway/vgw/m17link_vgw/api/routers/{lab,maps}.py` |
| Hebrew RTL page | `gateway/frontend/src/features/lab/` |
| Passive receiver providers, spectrum | `sdr/m17link_sdr/{provider,spectrum}.py` |
| Preview server, screenshots, examples | `tools/station_map/lab_{preview.py,screens.mjs,examples.py}` |

## Measurement model

A **record** is one observation: experiment, type (`sample`, `voice`, `message`, `position`, `marker`, `recovery`,
`link_state`), UTC, optional monotonic time with its boot id, observer (`A`, `B`, `SDR`), direction (`a_to_b`,
`b_to_a`, `unknown`), device id and callsign, position, metrics, codec, requested and effective mode, delivery, source
and evidence category. A **metric** is `{name, value, unit, kind, direction, source, why}` with `kind` one of
`measured`, `estimated`, `derived`, `unavailable`.

Rules enforced by the code (a record that breaks one is refused):

- `value` is empty exactly when the kind is `unavailable`, and then a reason is given. Missing is never zero.
- `rssi` is `measured` only with a calibrated basis. `ber` exists only from a known-pattern test (`bert`).
- `outbound` values come only from a peer report.
- A position is `valid`, `stale` (120 s or older), `unknown_age`, `invalid` or `missing`. Invalid and missing carry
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
| frame loss, consecutive loss | `frames_*`, `frame_loss`, `max_consecutive_loss` | **unavailable** live; `sequence_losses()` derives it where sequence numbers exist (imports, synthetic) |
| codec, requested and effective mode | record fields | requested mode from configuration; effective only if the source states it |
| delivery, ACK latency | `delivery` | yes, from message states |
| recovery duration | derived or `recovery_time` | derived from a failed attempt to the next success; silence decides nothing |
| provenance | `kind`, `source`, `category` | always |

### Statistics

- Voice frames of one transmission fade together. The 95 % interval uses the variance between transmissions, not the
  frame count, and the page shows the number of transmissions.
- Ratios of messages use the Wilson interval. `compare` says `better` only when intervals do not overlap and there
  are enough samples; otherwise `no_difference_shown` or `insufficient`.
- Ranges are reported apart for voice, text, position and recovery, only at measured checkpoints. Voice and position
  cannot be `met` on field data unless the number **sent** is declared, because a fully missed transmission leaves no
  record. `field_evidence` is true only when every record is `HARDWARE`.

## Map

- Positions of A and B, routes, last known position, age and stale state, distance and bearing, experiment markers,
  time filter, replay, per-direction colouring of measured points. Nothing is interpolated.
- A value measured by the fixed end is placed at the mobile radio's position report closest in time (at most 60 s)
  and marked `joined`. Without one it is counted `unplaced`.
- Offline: tiles come from installed MBTiles packages. `/api/v1/maps/offline` reports coverage, attribution and
  whether licence terms are recorded (`license` metadata). No tiles are downloaded and no public tile server is
  configured. An OSM-derived package needs its attribution and ODbL terms recorded by whoever installs it.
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
UTC and estimates the clock offset. `record_iq()` writes SigMF with a size limit and never overwrites.

Without SDR software or a device, the provider reports `ProviderUnavailable` and everything else works.

### Raspberry Pi 5 resources

| Item | HOST x86_64 (4 vCPU Xeon 2.8 GHz), measured 2026-12-24 | Pi 5 |
|---|---|---|
| Spectrum of a 1 s block, 250 kS/s | 6 ms | **not tested** (estimate 10–12 ms) |
| Channel estimate of a 1 s block | 7 ms | **not tested** (estimate 11–14 ms) |
| Synthetic provider per block, including signal generation | 107 ms | **not tested** (estimate under 0.25 s) |
| Store insert | 36 000 records/s | **not tested** (SD card dependent) |
| Disk | about 940 bytes per record; limit 500 000 records ≈ 470 MB | same |
| IQ recording, 250 kS/s complex64 | 2 MB/s, 7.2 GB per hour | same; use USB storage |

The estimates apply the 1.6–1.9 host-to-Pi ratio measured for the receiver in
[PI5_STAGE_A](../../../sdr/docs/PI5_STAGE_A.md). The receiver itself used 16 % of one Pi core at 1 MS/s there.
Running the provider **beside** the vehicle gateway on a Pi is not verified. The RSP1B has one user at a time: with
the `rsp1b` gateway backend active, the standalone provider is refused.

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

| Screen | File |
|---|---|
| Map, A→B | [1-map](screenshots/1-map.png) |
| Map, RSSI B→A | [2-map-rssi-b-to-a](screenshots/2-map-rssi-b-to-a.png) |
| Export dialog | [3-export](screenshots/3-export.png) |
| Graphs | [4-graphs](screenshots/4-graphs.png) |
| Events | [5-events](screenshots/5-events.png) |
| Comparison and ranges | [6-compare-ranges](screenshots/6-compare-ranges.png) |
| SDR | [7-sdr](screenshots/7-sdr.png) |
| Phone width, replay | [8-phone-replay](screenshots/8-phone-replay.png) |

All are SYNTHETIC. The map has no tile package installed, so there is no background map.
Example data: [examples/](examples/) (regenerate with `python tools/station_map/lab_examples.py`).

## Known limits

- The live recorder has no frame, CRC or sync counters, so live voice loss is `unavailable`.
- Checkpoints are recognised from a marker note typed exactly as `checkpoint 5 km`.
- Both directions are pooled in the range table; keep one experiment per configuration.
- The Hebrew word list is a project list, not a phonetically balanced or standardised test.
- The series and map views thin large histories for the browser; export keeps every record.
