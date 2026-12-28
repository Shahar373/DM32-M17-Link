<!-- SPDX-License-Identifier: MIT -->
# File and directory ownership

2026-12-24. The machine-readable rule list is [ownership.json](ownership.json): **first match wins, so every path has exactly one
owner**. It extends [PARALLEL_SESSIONS.md](../development/PARALLEL_SESSIONS.md); for FP3.1 it **replaces** that page's
"branch from `develop`" (and the same line in [AGENTS.md](../../AGENTS.md)): branches start at the FP3.1 coordination commit and
merge into `integration/field-preview-3.1`.

```bash
python tools/fp31/check_ownership.py --who <path>
```

```bash
python tools/fp31/check_ownership.py --session S1 --base <coordination commit>
```

## Matrix

In the table, `V` = `gateway/vgw/m17link_vgw`, `F` = `gateway/frontend/src`, `SDK` = `host/sdk/python/m17link`.

| | Branch | Owns |
|---|---|---|
| **S1** updater | `feature/fp31-quick-updater` | `updater/`, `V/update/`, `V/api/routers/update*`, `F/features/update/`, `gateway/deployment/updater/`, `windows/FP31_UPDATE*`, `tests/fp31_updater/` |
| **S2** Studio and CPS | `feature/fp31-studio-cps` | `studio/`, `SDK/cps.py`, `SDK/domain/`, `F/features/cps/`, `V/api/routers/cps*`, `adapters/`, `windows/` (other), `tools/apps/`, `tools/windows/`, `tests/fp31_studio/`, `tests/sdk/test_cps*` |
| **S3** firmware | `feature/fp31-firmware-experience` | `firmware/`, `core/`, `host/kiss/`, `SDK/kiss.py`, KISS interface, host contract and HD serial documents, `tests/fp3/`, `tests/unit/`, `tests/fp31_firmware/`, `tools/{fp3,fwmatrix,radio_ui,ui_mock,ui_previews,firmware-validation}/` |
| **S4** Gateway operations | `feature/fp31-gateway-operations` | the rest of `gateway/` (runtime, API shell, storage and migrations, config, events, security, Telegram, messages, web shell, frontend packages), `datavoice/`, the rest of `host/` (including `devlock.py`, `messenger.py`), `tests/{gateway,datavoice,sdk}/` |
| **S5** adaptive research | `research/fp31-adaptive-link` | `research/fp31-adaptive-link/` only |
| **S6** maps and analytics | `feature/fp31-mapping-analytics` | `station_map/`, `sdr/`, `SDK/location.py`, `SDK/telemetry/`, `V/{location,lab}/`, `V/fieldtelemetry.py`, `V/gwpos.py`, map and lab routers, map, chart and telemetry pages, `tools/{analyzer,station_map}/`, `tests/{station_map,sdr}/` |
| **S7** integration | `integration/field-preview-3.1` | everything else: `docs/`, `.github/`, root files, other `tools/` and `tests/`, `hddata/`, `home_station/`, `plugins/`, `upstream/`, older `research/` |

Long Range Data research, apart from FP3.1 ([lrd](lrd/PLAN.md#owners)): **LRD-S1** `research/lrd/hardware/`, **LRD-S2** `research/lrd/signal-lab/`, **LRD-S3** `research/lrd/independent-review/`, nothing else.

Every session also owns `docs/fp31/s<N>/`, `.github/workflows/fp31-s<N>-*` and `gateway/tests/**/test_fp31_s<N>_*`.

## Frozen (S7 holds them; nobody edits them during parallel work)

| Path | Why |
|---|---|
| `tools/fp3-kit/`, `docs/fp3-kit/`, `tests/fp3_kit/` | pinned release kit of the installed image |
| `firmware/upstream.lock` | S3's path, but changed only as an explicit task |
| `hddata/`, `gateway/HDDATA_PIN` | wire contract pinned between firmware and gateway |
| `research/m17link-hd-voice-data/` | evidence, including the negative adaptive result |
| `gateway/m17link_gateway/` | Phase 10 gateway (S4's path): fixes only, no new features |

S1 **reuses** the kit's logic by importing or copying into `updater/`; it does not edit the kit.
S5's simulations may read `research/m17link-hd-voice-data/` and import from it; they do not change it.

## Hot files with one owner

| File | Owner | Others get |
|---|---|---|
| `V/api/__init__.py` | S4 | a router module they own, mounted by S4 |
| `F/App.tsx`, `components/Layout.tsx`, `components/nav.ts`, `api/types.ts`, `i18n/*` | S4 | their own `features/<area>/` with its own types and catalog |
| `V/storage/__init__.py` (migrations) | S4 | a requested migration |
| `V/config/__init__.py`, `V/events/__init__.py` | S4 | a requested section or event type |
| `SDK/kiss.py` | S3 | capability bits on request |
| `SDK/devlock.py` | S4 | the lease API |
| `firmware/scripts/build_profiles.sh` | S3 | a requested flag or profile |
| `.github/workflows/ci.yml` and other existing workflows | S7 | their own `fp31-s<N>-*.yml` |
| `requirements*.txt`, `package.json` in `gateway/` | S4 | a requested dependency, with its reason |

## Enabling work (first commits, so that others are not blocked)

| Owner | First deliverable | Unblocks |
|---|---|---|
| S4 | router mounting; `features/` loading with per-feature catalogs; the lease release/resume API with a simulator test | S1, S2, S6 |
| S3 | capability bit and control-operation assignments; a list of CPS limits from the firmware | S1, S2 |
| S2 | the codeplug revision and diff module | S1 (backup), S4 |

Until then the others develop against the contract and a fake. S7 merges enabling commits early, on their own.

## Crossing a boundary

1. Write `docs/fp31/s<N>/requests/NNN-<slug>.md`: file, change wanted, why, contract affected, test that shows it.
2. The owner does it on **their** branch, or writes why not. The requester never edits the file.
3. A change to [SHARED_CONTRACTS.md](SHARED_CONTRACTS.md) is requested the same way from S7 and raises the revision.
4. An urgent exception: the coordinator authorizes it in writing; the hand-off records it.

Every session ends with the hand-off template of PARALLEL_SESSIONS.md, and with the check above returning 0.
