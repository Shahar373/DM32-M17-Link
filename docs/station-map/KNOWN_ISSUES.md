# Station Map: known issues and limits (Phase 13A)

Status at the end of Phase 13A. "Not verified" means it was not possible in this environment, not that it is
known to fail.

## Not verified

| Item | Why | What would verify it |
|---|---|---|
| **Windows 11 launchers** (`INSTALL_MAP.bat`, `START_MAP.bat`, `START_MAP_DEMO.bat`, `TEST_MAP.bat`, `OPEN_MAP_DATA.bat`) | written and reviewed, but this session ran on Linux: no `.bat` was executed | run them once on Windows 11 with Python 3.12 x64 (HANDOFF.md §2 lists the expected output) |
| Raspberry Pi 5 | no Pi available; no performance claim is made from the x86 figures | `perf_run.py` on the Pi (PERFORMANCE.md §5) |
| Real radios, real GPS, real SDR | no hardware in this session (and none may be used); all data is simulated | the physical tests in HANDOFF.md §5 |
| VD location over the air | never verified anywhere in the project (GPS_FIRMWARE_AUDIT.md §6) | two radios, sharing on, SDR receiving |
| Browsers other than Chromium | screenshots and checks used headless Chromium (Playwright); Edge is Chromium-based; Firefox and Safari were not tried | open the page in Firefox |
| Mobile devices | emulated (Pixel 7 profile) only | a real phone on the LAN (`--host`, access token) |
| Screen readers | keyboard navigation, focus order, ARIA labels and contrast were done; no screen-reader session | NVDA on Windows |
| Hebrew wording | written by the developer of this phase; a native-speaker review of terminology is recommended | review of `web/i18n.js` |

## Limits by design

* **No fix time in today's VD location** ⇒ such positions are at best "Recent" with "fix time unknown", and
  duplicate detection between receivers relies on message id or on equal coordinates within 10 s.
* **The VD message-id dedupe window** is a 30-second bucket of the receive time: two receivers whose receive
  times fall on both sides of a bucket boundary produce two reports for one transmission. Both are kept as one
  station and one marker; only the history gets one extra point. Option B (fix time) removes this.
* **A fixed (typed-in) position** cannot be told from GPS in VD v1; with the v2 proposal it is not shown as a fix.
* **Raster maps only**; vector MBTiles (`pbf`) are listed as unavailable.
* **No terrain, no coverage, no ranging**: the map shows reported positions only; distances are geodesic
  distances between reported points, not radio range.
* **The demo map** is 1:10m Natural Earth: no streets; borders are de-facto lines; the edge of its detailed area
  (zoom 5–10, 29.2–33.6 °N, 33.6–36.4 °E) is visible as a faint line over the coarser whole-world layer.
* **Reverse proxy under a sub-path** (`/map/`) is not supported (the page uses absolute paths); a whole host or
  port works (INTEGRATION_CONTRACT.md §7).
* **Real-station history** is one global switch (off by default), not per station.
* **No encryption at rest** of the database; protection is the operating-system account.
* **Any local process can read** the station list on loopback (it cannot change anything without a token).
* **Labels are hidden** automatically when more than 150 markers are shown below zoom 12 (they would overlap);
  the selected station keeps its label.
* **Clocks**: a report whose receive time is more than 120 s ahead of the PC clock is rejected; a PC with a wrong
  clock makes all ages wrong. The page corrects for the browser/server clock difference only.
* **Simulation** obeys speed, turn and acceleration limits per profile but follows no road network.

## Minor

* Python 3.12 test run shows one deprecation warning from Starlette's test client (`httpx` → `httpx2`); it
  concerns only the test client, not the application.
* In headless Chromium without a GPU the frame rate with 500 animated markers is lower than on a desktop browser
  with GPU acceleration (PERFORMANCE.md); measured figures are given as they are.
