# Station Map handoff (Phase 13A, Session 2)

Branch `claude/dreamy-pasteur-3v0ec5` (the preferred name `feature/station-map` was not available to this
session; the work is self-contained under the directories below, so it can be moved to any branch name). Base
commit `5be7a85`. Not merged anywhere.

## 1. What is where

| Path | Content |
|---|---|
| `station_map/` | the application (Python package `m17link_station_map`), launchers, `requirements*.txt`, `pyproject.toml`, examples |
| `tests/station_map/` | pytest suite (Python ↔ JS parity test uses Node.js if present) |
| `tools/station_map/` | performance and endurance (`perf_run.py`, `bench_ingest.py`), browser check and screenshots (`ui_check.js`), gallery (`make_gallery.py`), simulated producer (`ws_producer.py`), demo-map renderer (`make_demo_map.py`) |
| `docs/station-map/` | this documentation set |
| `docs/development/ui-previews/station-map/` | screenshots, `gallery.html`, `gallery.pdf`, `ui-metrics.json` |

No file outside these directories was changed.

## 2. Windows 11 setup (exact steps)

Requirements: Windows 10/11 x64, **Python 3.12 x64** from python.org with "Add python.exe to PATH" ticked
(the `py` launcher is used when present), internet access once for the three packages. No Docker, no admin
rights, no compiler.

1. Get the branch (ZIP from GitHub or `git clone` then `git checkout claude/dreamy-pasteur-3v0ec5`).
2. Open the `station_map` folder and double-click **`INSTALL_MAP.bat`**. It creates `station_map\.venv`,
   installs FastAPI, uvicorn and websockets, runs the self-test and prints the data folder. Expected end:
   `database ok: wal, …`, `maps: 1 available of 1`, `simulator ok`, `Installed.`
3. **`START_MAP_DEMO.bat`**: starts the map with the simulated network (1 stationary + 5 moving stations) and
   opens `http://127.0.0.1:8417/` in the default browser. Other scenarios:
   `START_MAP_DEMO.bat --scenario hundred` (also `edge-cases`, `ten`, `fifty`, `five-hundred`).
4. **`START_MAP.bat`**: real data only (empty until a producer sends reports). The window must stay open;
   close it or press Ctrl+C to stop.
5. **`TEST_MAP.bat`**: installs pytest/httpx into the venv on first use, runs the self-test and the test suite,
   writes `test-results.txt`. Expected: `… passed`, `ALL TESTS PASSED`.
6. **`OPEN_MAP_DATA.bat`**: opens `%LOCALAPPDATA%\M17Link\StationMap` (database, `config.json`,
   `ingest_token`, `maps\` for your `.mbtiles` files).

Offline installation: on a connected PC run
`py -3.12 -m pip download -d wheels -r requirements.txt --only-binary=:all: --platform win_amd64 --python-version 3.12`
and copy the `wheels` folder next to `INSTALL_MAP.bat`; it is then used automatically.

Windows Defender Firewall does not prompt: the map listens on 127.0.0.1 only.

## 3. Linux (and Raspberry Pi OS)

```bash
cd station_map && ./start_map.sh demo
```

`./start_map.sh` (real data), `./start_map.sh test` (tests). Python 3.11+ with `venv`.

## 4. Everyday commands

```bash
python -m m17link_station_map check
```

```bash
python -m m17link_station_map maps import my-region.mbtiles
```

```bash
python -m m17link_station_map replay station_map/examples/events.jsonl
```

```bash
python -m m17link_station_map export --format gpx --out tracks.gpx --yes
```

## 5. Physical tests still required

None of these was possible in this session (no hardware may be used).

1. **Two DM-32UV radios** with the M17Link firmware, "Share my position" on one: confirm that the other radio
   and an RSP1A receiver decode the VD location, and that the map (via the SDR adapter, once Session 1 wires it)
   shows one station with "fix time unknown".
2. **GPS hardware** of the DM-32UV: does it get a fix, how often, how accurate (HW5 is open).
3. **Sharing off**: with sharing off on the radio, nothing is transmitted (check with the SDR) and nothing
   reaches the map.
4. **Two receivers** hearing the same transmission: one marker, both receivers listed, one duplicate counted.
5. **Radio reboot** during reception: no duplicate swallowing, no marker jump.
6. **Windows 11 PC**: steps of §2, the demo for 30 minutes, then `TEST_MAP.bat`.
7. **Raspberry Pi 5**: `perf_run.py --scenario hundred --minutes 30` and `five-hundred`, compared with
   PERFORMANCE.md (no Pi figure exists yet).
8. **Real MBTiles** of the operating area (licensed for offline use) at zoom 12–16: smooth panning, attribution.

## 6. Where to continue

* Session 1 requests and Session 3 options: [INTEGRATION_CONTRACT.md](INTEGRATION_CONTRACT.md) §7–§8.
* Open decisions: [PRIVACY.md](PRIVACY.md) §7, [GPS_FIRMWARE_AUDIT.md](GPS_FIRMWARE_AUDIT.md) §7.
* Limits: [KNOWN_ISSUES.md](KNOWN_ISSUES.md).
* Measurements: [PERFORMANCE.md](PERFORMANCE.md). Final report in Hebrew: [REPORT_HE.md](REPORT_HE.md).

## 7. State at handoff

* `python -m pytest tests/station_map -q`: 143 passed (Python 3.13.18; Python 3.12.3 also run).
* `tools/station_map/ui_check.js`: 21 of 21 browser checks passed (headless Chromium).
* Database schema version 2 (hashed dedupe keys); version-1 files are upgraded on open.
* Code map: [ARCHITECTURE.md](ARCHITECTURE.md).
