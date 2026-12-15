# Parallel development sessions

Phases 12–15 ran four Claude Code sessions in parallel. Phase 16 merged them without conflicts because each one
owned different files. This page makes that the rule.

## Principles

1. **Every session starts from `develop`**, on its own branch (`claude/<name>` is fine), and ends with a PR into
   `develop`. Sessions never merge into each other's branches.
2. **File ownership.** Before starting, a session writes down the folders it will change. Two sessions never own
   the same file. If a session needs a change in a file it does not own, it writes an **integration request**
   (as Session 3 did in [INTEGRATION_REQUESTS.md](../home-station/INTEGRATION_REQUESTS.md)) instead of editing it.
3. **Shared contracts are versioned.** Formats crossing sessions (`m17link.location.v1`, the VD protocol, the
   gateway REST API, session-log events) change only by a new version, and the old one keeps working.
4. **Hot files.** `firmware/scripts/build_profiles.sh`, `.github/workflows/ci.yml`, `README.md`, `STATUS.md` and
   `ROADMAP.md` are edited by many sessions. Keep edits to them small, in separate hunks, and mention them in the
   hand-off.
5. **No session changes the RadioFoundry pin**, flashes, transmits or uses real Telegram.
6. An integration session (`integration/<name>`) merges finished session branches in a stated order, runs the full
   test set, and records conflicts and decisions in a merge report.

## Ownership map (default)

| Area | Folders |
|---|---|
| Radio firmware and UI | `firmware/`, `tools/ui_mock/` |
| Core, SDK, KISS | `core/`, `host/`, `tests/sdk`, `tests/integration` |
| SDR receiver | `sdr/`, `tests/sdr` |
| Gateway | `gateway/`, `tests/gateway` |
| Station Map | `station_map/`, `tests/station_map` |
| Home Station | `home_station/`, `tests/home_station` |
| Studio / CPS / OnAir | `studio/`, `plugins/` |
| Memory and build tools | `tools/memory`, `tools/fwmatrix`, `docs/memory` |
| Integration and CI | `.github/`, `tests/system`, `tools/demo`, `tools/phase16`, `docs/phase16` |

## Session-start template

Copy into the first commit message or `docs/coordination/<session>.md`:

```markdown
# Session <n>: <title>
- Branch: claude/<name>  (from develop @ <sha>)
- Goal: <one sentence>
- Owns (may edit): <folders>
- Reads only: <folders>
- Shared contracts used: <name@version>
- Will NOT do: flash, transmit, real Telegram, change the RadioFoundry pin, force-push
- Expected hot-file edits: <file: what>
```

## Hand-off template

```markdown
# Hand-off: Session <n>
- Branch and last commit: <branch> @ <sha>; PR: #<n> → develop
- Done (with evidence label HOST/SIMULATION/SYNTHETIC/HARDWARE): ...
- Not done / blocked (and why): ...
- Tests run and results (commands): ...
- Contracts changed (old version still supported?): ...
- Integration requests for other owners: ...
- Hot files touched: ...
- Hardware checks needed before this can be called validated: ...
- Next step: ...
```
