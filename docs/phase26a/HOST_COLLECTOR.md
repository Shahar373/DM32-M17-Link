<!-- SPDX-License-Identifier: MIT -->
# Phase 26A: the host collector

`tools/device-diagnostics/devdiag.py` (version 1.0.0), Python 3.10 or newer (Windows 11 with Python 3.12 x64 is the
target), standard library plus `pyserial` for `collect` only.

## Read-only by construction

- It talks to a radio only in `collect`, only on a port the operator names (`COM1`…`COM999` or `/dev/tty…`), and only
  after the operator types `READ` (or passes `--yes` in a script).
- It does not open the port itself: it runs RadioFoundry's debug client `rfoundry_debug.py` with one of **seven fixed
  requests** (`ALLOWED_REQUESTS`): `version`, and `view --section` for `m17_diag`, `m17_diag_audio`, `m17_diag_err`,
  `m17_stack`, `tasks`, `m17_diag_atest`. Any other request is refused before a process starts.
- The client must be a file named `rfoundry_debug.py`; nothing else is executed.
- Of each answer, only keys with that section's prefixes are kept; values are checked against the documented types;
  everything else is dropped and counted (`parse.dropped_keys`), never shown.
- An answer over 64 KiB, a timeout or a client that does not start marks the section unavailable. If the first view
  (`m17_diag`) times out, the rest are skipped: the tool does not keep knocking.
- It never flashes, keys the transmitter, writes a setting or the flash, resets the radio, or reads memory by
  address. It uploads nothing; every output is a local file.

## Commands

| Command | What |
|---|---|
| `demo [--scenario NAME\|all]` | SYNTHETIC snapshots from the fixtures and a before/after comparison (the default) |
| `ports` | Serial port names (nothing is opened) |
| `collect --port COMn [--client PATH] [--label TEXT] [--yes]` | Read the radio |
| `parse FILE [--kind K]` | A saved answer (text) to a snapshot; kind FILE unless stated |
| `compare BEFORE.json AFTER.json` | What changed: heap, stacks per task, errors, audio counters, uptime |
| `report SNAPSHOT.json` | The HTML and text report again |
| `open [PATH]` | Open a report (the newest when no path is given) |
| `check` | Python, pyserial, the debug client, the dashboard |
| `stress [--cycles N]` | The parser on synthetic and damaged answers |

Outputs: `tools/device-diagnostics/results/<UTC time>_<command>/` with `snapshot.json`, `summary.txt` and
`report.html` (the offline dashboard with the snapshot embedded). Exit status: 0 done, 1 a FAIL (or a regression in
a comparison), 2 bad input or a blocked step.

## The debug client

`rfoundry_debug.py` comes from the RadioFoundry tree the firmware was built from (`firmware/_work/pr/tools/` after
`firmware/scripts/build_profiles.sh --prepare`; overlay 1400 teaches it the section names 50 to 53). Pass its path with
`--client` when it is elsewhere. `devdiag.py check` says whether it was found.

## Windows launchers (in `tools/device-diagnostics/`)

| File | What |
|---|---|
| `INSTALL_DIAGNOSTICS.bat` | Creates `.venv` next to it and installs `requirements.txt` (pyserial, pytest) |
| `START_DIAGNOSTICS_DEMO.bat` | `demo`, then opens the dashboard: no radio needed |
| `COLLECT_DIAGNOSTICS.bat` | Lists ports; asks for the port, the debug client's path and a label; asks for `READ`; collects into `results\` |
| `COMPARE_DIAGNOSTICS.bat` | Compares two snapshot files (drag both onto it) |
| `OPEN_DIAGNOSTICS_REPORT.bat` | Opens the newest report |

Linux and WSL: `install_diagnostics.sh`, `start_diagnostics_demo.sh`, `collect_diagnostics.sh`,
`compare_diagnostics.sh`, `open_diagnostics_report.sh`.

## The dashboard

`dashboard.html`: one offline file (Content-Security-Policy `default-src 'none'`, no network, no `innerHTML`), English
and Hebrew (right to left), dark and light. Cards: identity, uptime and reset, memory, stacks (a bar per task with the
128 B and 64 B lines), battery, GPS, messages, voice engine, Audio Test, error log, privacy, and a comparison view.
Every value carries its kind: SYNTHETIC, FILE or HARDWARE. Without a snapshot it shows the embedded SYNTHETIC
examples (`make_dashboard.py` writes them from the fixtures; `--check` keeps them current).

## Privacy

Collected: the counters in [TELEMETRY_SCHEMA.md](TELEMETRY_SCHEMA.md). Never collected: coordinates, message contents,
call signs, audio, memory contents, crash registers, the codeplug. Text values (version, profile, task names) are
limited to 40 safe characters. No telemetry leaves the computer.

## Tests

`tests/device_diagnostics/test_devdiag.py` (65 tests): parsing, units, unknowns, schema mismatch, section 53, hostile
keys and values, HTML escaping, the allowlist (a refused request never starts a process), port names, the
confirmation, a mock client (ok, timeout, disconnect, garbage, old firmware, hostile, huge), rapid repeats, compare,
the command line, a 10,000-cycle stress run, the dashboard's offline checks and the launchers. Results:
[TEST_RESULTS.md](TEST_RESULTS.md).
