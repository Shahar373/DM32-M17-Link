<!-- SPDX-License-Identifier: MIT -->
# Baseline audit

2026-12-24. Read-only. Base `159827692c18191d291757773aa9d858cb6113c6` = head of both `integration/field-preview-3` and
`integration/field-preview-3.1` at the start (verified after fetch). It contains the firmware source `5ea1b0d`; after that commit
only `docs/` and two kit JSON files changed, so firmware and gateway code equal the installed source.

## Branches

The clone was shallow; it was deepened before comparing (918 commits).

| Branch | Commits not in the baseline |
|---|---|
| `develop`, `main`, `integration/field-preview-3`, `integration/fp3-gateway`, `integration/fp3-hd-lab`, `integration/fp3-full-duplex-features`, `research/m17link-hd-voice-data` | **0** |
| `release/fp3-rc1-preparation` | **2** |
| `review/fp3-release-readiness` | **19** |

Other historical branches were not compared one by one.

### `release/fp3-rc1-preparation` (merge base `48779bb`)

`f7185cf`, `1d71e79`: `tools/fp3-kit/st02/{st02.py,README.md}`, `tests/fp3_kit/test_st02.py`, two lines in `fp3-kit-ci.yml`.
**Relevant and missing**: the only automation of ST-02. Take `1d71e79` state. See [ST02_CURRENT_STATE.md](ST02_CURRENT_STATE.md).

### `review/fp3-release-readiness` (merge base `7261563`)

19 commits, only under `review/fp3/` (60 files): the independent acceptance report, its reports and tests. No product code.
The findings it reports as repaired (FW-01, FW-02, FW-09, INT-03, GW-01…GW-13, HD-02, CT-02, KIT-01…05, K19) have their fixes in
the baseline by the review's commit list; **the review's tests were not rerun here.** Relevant and missing as *evidence and tests*,
not as code. `field-preview-3/README.md` links to it on its branch. Recommendation: leave it there; decide in integration
whether any of its tests become permanent regressions.

Neither branch was merged or cherry-picked.

## Existing capabilities (do not rebuild)

| Area | Where |
|---|---|
| Vehicle gateway: API :8480, auth, CSRF, events, messages with delivery states, TTL, dedup, reliable messaging, Telegram outbox, voice, HD LIVE, HD DATA, radio stop, TX gate, RSP1B diversity, telemetry, offline MBTiles | `gateway/vgw/m17link_vgw/` |
| Web app: React, 16 pages, Hebrew and English with key parity, RTL, PWA | `gateway/frontend/` |
| Phase 10 gateway :8017 (second, older gateway; still used by Studio, Home Station, Windows launcher) | `gateway/m17link_gateway/` |
| SDK: KISS, messenger, CPS model v2 with validate, digest and backup, location v1, telemetry, device lock | `host/sdk/python/m17link/` |
| Studio: PySide6, incl. an offline CPS view; no radio codeplug access | `studio/` |
| Station Map, Home Station | `station_map/`, `home_station/` |
| SDR receive chain incl. SDRplay RSP1A/RSP1B and Pluto | `sdr/` |
| Firmware: overlays 0001–2210, apps, host interface, roles, stack floors, profiles incl. lean | `firmware/` |
| Install kit: identify, backup, storage check, merge, preflight, read-back, rollback check (does not write) | `tools/fp3-kit/` |
| Windows: batch files building a venv; no installer | `windows/`, `tools/apps/` |
| Pi deploy, upgrade, rollback of the **software** | `gateway/deployment/`, `gateway/deploy/` |

Not present: any in-product flasher; radio codeplug read/write; a web CPS; a single link-mode value; automatic gateway role;
a serial hand-over; a runtime hardware ID; range-campaign records.

## Radios and documents

- Data flash: A Puya `852018`, B Winbond `ef4018`; both program flash `c84014`; calibration A `0x0B3000`, B `0x0A7000`
  (owner-reported identities in the [kit hand-off](../fp3-kit/HANDOFF.md)). The brief's assignment matches. No per-chip firmware path was found.
- Out of date (left as they are): `STATUS.md` (FP2.1), `ROADMAP.md` in places, `docs/fp3/FULL.md` size and hash,
  `docs/hardware/HARDWARE_PROFILE.md` ("one unit"), `docs/LICENSES.md` (says IMBE is in no firmware image; the FP3 full image has it).

## Owner reports newer than the repository

Recorded **2026-12-24** from the coordinator's brief. Category **OWNER-REPORTED HARDWARE**. No session saw evidence; they do not
change earlier records.

| ID | Report |
|---|---|
| OR-1 | Both radios are flashed and verified |
| OR-2 | IMBE 4400 voice between the radios works, subjective quality excellent |
| OR-3 | Radio-originated messages reach the dashboard |
| OR-4 | Telegram Live, HD LIVE, HD DATA, GPS and Gateway TX are configured, **not fully verified end to end** |
| OR-5 | ST-02 is incomplete |

Not reported: image hashes now installed, how radio A was installed, what transmit tests preceded OR-2 and on what load.
Earlier record (2026-12-23): radio B installed and read back; radio A approved for preparation only; no TX stage approved.

## Method and limits

Code and documents were read, several parts by delegated read-only agents; key claims were spot-checked. No firmware was built,
so sizes, stacks and hashes come from committed records. No hardware, Pi, Telegram account or radio backup was accessed.
