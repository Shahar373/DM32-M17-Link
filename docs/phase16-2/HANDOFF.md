# Hand-off: Phase 16.2 (application stabilization)

- **Branch and PR:** `fix/application-stabilization`, from `develop` @ `4f93987`; PR
  [Shahar373/DM32-M17-Link#4](https://github.com/Shahar373/DM32-M17-Link/pull/4) → `develop`. Left open, not merged.
  The last commit is the PR head.
- **Done** (every item HOST / SIMULATION / SYNTHETIC, none HARDWARE):
  - K7: firmware and release jobs upload evidence only.
  - K11: Studio is the entry point and starts the Station Map, Gateway and Home Station.
  - K12: legacy Gateway tokens get a 30-day grace period (schema v5).
  - K13: the four suites run in one pytest process.
  - K16: portable device lock; `windows-apps` CI job.
  - K18: Station Map retention, archive and restore in the API and UI (schema v3).
  - IR-7: `synthetic_repeat` now reaches `make_source()`.
  - Windows launchers (`windows/*.bat`, `tools/apps/m17link_apps.py`).
  - Pi 24 h validation runner with resume.
  - Home Station performance (`/conversations` 193 → 53 ms at 100k messages).
  - 120-minute endurance runs before and after, plus scale runs at 1–1000 stations.
  - 23-screen offline gallery.
  - Documents in this folder.
- **Not done, or blocked, and why:**
  - Nothing was run on a Raspberry Pi or an end user's Windows PC (no hardware in this session):
    [HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md).
  - Gateway systemd memory limits are not set until Pi numbers exist.
  - UI findings U3–U5 and U8 are open ([UI_REVIEW.md](UI_REVIEW.md)).
  - `/conversations` still scans every message; a summary table needs a schema change.
  - K14 not changed.
  - Gateway RSS floor still rises slowly after 120 min (also on the baseline): leak vs cache needs a 24 h run (N14).
  - Station Map `/stations` is linear in the station count (200 ms p95 at 1000 stations): paging or a bounding box
    is an API change, left open (N13).
  - Phase 17 (encryption) not started.
- **Tests run and results:** [TEST_RESULTS.md](TEST_RESULTS.md); CI: [CI_REPORT.md](CI_REPORT.md).
- **Contracts changed:**
  - Gateway DB schema v4 → v5 (automatic migration; a pre-upgrade backup is taken by `upgrade.sh`). Legacy tokens
    keep working for 30 days.
  - Station Map DB schema v2 → v3 (adds `archived`; automatic).
  - Home Station gains an index with no version change.
  - No wire-format change.
  - New Station Map API endpoints: `GET /api/v1/stations-archive` and `POST /api/v1/stations/{id}/restore`.
    Archiving itself is automatic, by policy. `GET /api/v1/stations/{id}` also answers for an archived station
    (`"archived": true`). Existing endpoints are otherwise unchanged.
- **Integration requests:** [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md).
- **Hot files touched:**
  - `.github/workflows/ci.yml`
  - `host/sdk/python/m17link/devlock.py`
  - `tests/*/__init__.py` and the suites' `conftest.py` imports
- **Hardware checks needed before "validated":** P1–P8 (Pi 5), W1–W6 (Windows PC).
- **Next step:**
  - Owner review of the PR.
  - Run P1/P2 with `tools/phase16_2/pi_validation.py`.
  - Add `windows-apps` to the required checks once it is stable.
