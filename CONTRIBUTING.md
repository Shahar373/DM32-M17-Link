# Contributing

## Branches

| Branch | Purpose | Merges into |
|---|---|---|
| `main` | stable, accepted baseline; protected | – |
| `develop` | integrated development; protected | `main` through `release/*` |
| `feature/*`, `fix/*`, `refactor/*`, `docs/*` | one focused change | `develop` |
| `claude/*` | a Claude Code session's branch (accepted like `feature/*`) | `develop` |
| `integration/*` | merging several sessions' work | `develop` |
| `release/*` | release preparation | `main` and back into `develop` |
| `hotfix/*` | urgent fix of `main` | `main` and `develop` |

Never force-push a shared branch, never rewrite pushed history, never delete a branch with unique commits. Details:
[docs/development/GIT_WORKFLOW.md](docs/development/GIT_WORKFLOW.md); several sessions in parallel:
[PARALLEL_SESSIONS.md](docs/development/PARALLEL_SESSIONS.md).

## Before opening a pull request

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j && ctest --test-dir build
python -m venv .venv && . .venv/bin/activate
pip install -r gateway/requirements.txt -r station_map/requirements.txt -r home_station/requirements.txt \
            -r sdr/requirements.txt pytest httpx websockets
python -m pytest -q tests/gateway        # each suite in its own process: their conftest modules share a name
python -m pytest -q tests/home_station
python -m pytest -q tests/station_map
python -m pytest -q tests/system
python tools/repo/check_links.py
```

Firmware changes also need a build and the stack gate; see
[docs/development/BUILD_MATRIX.md](docs/development/BUILD_MATRIX.md). Everything else:
[TESTING.md](docs/development/TESTING.md).

## Rules that are not negotiable

- **No transmission without the operator's explicit action.** Tests use simulated radios, mock Telegram and
  synthetic IQ only. Never connect a test to a real radio, SDR or Telegram account.
- Do not remove or weaken a safety check (TX guard, RX-only profiles, the airband / broadcast-FM TX block,
  location consent, the stack gate) to make something pass.
- Label every result: HOST, SIMULATION, SYNTHETIC or HARDWARE. Never present a simulated result as a hardware one.
- No credentials, tokens, chat IDs, exact home positions or private recordings in commits, issues or logs.
  `.gitignore` blocks the usual files; evidence logs that must be committed are added with `git add -f`.
- The RadioFoundry pin (`firmware/upstream.lock`) changes only in a PR whose purpose is that change.
- Code, comments, commits and technical docs are in English; user-facing strings exist in English and Hebrew.

## Commit messages

Imperative subject (≤ 72 characters), a blank line, then what changed and why. Mention the phase or issue.
