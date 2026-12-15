# Phase 16I — CI report

Everything CI runs is software: simulated radios and receivers, synthetic IQ and positions, `MockTelegramApi`.
Nothing is flashed and nothing transmits. GitHub runners are not Raspberry Pis, so no CI number is a Pi number.

## 1. Workflows

| Workflow | Trigger | Permissions | Purpose |
|---|---|---|---|
| [`ci.yml`](../../.github/workflows/ci.yml) | push, pull_request, manual | `contents: read` | every check a PR needs (§2) |
| [`long.yml`](../../.github/workflows/long.yml) | weekly (Sunday 03:17 UTC), manual | `contents: read` | expensive runs: scale, memory growth, WebSocket latency, gateway stress (15 min), endurance (input, default 30 min), firmware reproducibility (`build_lean.sh --twice`) |

Phase 16I changes:
- `concurrency` cancels a superseded PR run.
- New jobs `apps` (Python 3.11 and 3.12), `apps-arm64` and `memory-and-docs`.
- The Phase 16G end-to-end scenarios (`tests/system`) run in `apps` and `apps-arm64`.
- `long.yml` added, so long runs stay out of pull requests.
- The Windows validation job now finds the packaged library (`M17LINK_LIB`).
- The demo launcher check prints the log tail of an app that exits.

## 2. Jobs in `ci.yml`

| Job | Runner | What it proves | Typical time |
|---|---|---|---|
| `linux` | ubuntu-24.04 | C build and unit tests, SDK/integration/tools/SDR tests, voice end-to-end with SP5WWP's decoders, conformance suite, KISS self-test, OnAir package, synthetic SigMF recordings | ≈ 15 min |
| `gateway` | ubuntu-24.04, Python 3.11 | gateway tests, offline demo check, quick stress, isolated install | ≈ 4 min |
| `apps (3.11)`, `apps (3.12)` | ubuntu-24.04 | Station Map, Home Station, device lock, stack gate, location parity, 35 end-to-end scenarios, unified demo launcher | ≈ 6 min |
| `apps-arm64` | ubuntu-24.04-arm | the Python applications and end-to-end scenarios on aarch64 (the Pi's architecture, not a Pi) | ≈ 8 min |
| `memory-and-docs` | ubuntu-24.04 | memory tooling and golden files, every relative documentation link | < 1 min |
| `sanitizers` | ubuntu-24.04 | ASan/UBSan on the C core | ≈ 5 min |
| `windows-mingw-cross`, `windows-msvc`, `windows-validation` | ubuntu / windows-2022 | Windows builds and the packaged self-test | ≈ 10 min |
| `firmware` | ubuntu-24.04 | pinned RadioFoundry + PR 1593, RX-only and RX+TX profiles, TX guard proofs, host tests, UI flows, stack check, LGPL relink kit, offline preflight | ≈ 25 min |
| `codec2-research` | ubuntu-24.04 | c2x1600 unit tests, pitch gate, size/stack builds (linked only) | ≈ 6 min |
| `release` | ubuntu-24.04 | assembles the bundle from the other jobs' artifacts (no publication) | ≈ 2 min |

## 3. Required checks (recommended)

For `develop` and `main`:
- `linux`
- `gateway`
- `apps (3.11)`
- `apps (3.12)`
- `memory-and-docs`
- `firmware`

`apps-arm64`, the Windows jobs, `sanitizers` and `codec2-research` stay informative. They are slower, or depend on a runner type that can be queued for a long time.

### Reproduce locally

```bash
source .venv/bin/activate
cmake -S . -B build && cmake --build build -j && ctest --test-dir build      # linux (C part)
tools/scripts/build_codec2.sh
export M17LINK_CODEC2="$PWD/build/codec2/install/lib/libcodec2.so" QT_QPA_PLATFORM=offscreen
python -m pytest -q tests/integration tests/sdk tests/tools tests/sdr        # linux (Python part)
python -m pytest -q tests/gateway                                            # gateway
python -m pytest -q tests/station_map; python -m pytest -q tests/home_station; python -m pytest -q tests/system  # apps
python tools/demo/launch_demo.py --check
python -m pytest -q tests/memory && python tools/repo/check_links.py         # memory-and-docs
firmware/scripts/fetch_radiofoundry.sh && firmware/scripts/fetch_toolchain.sh
firmware/scripts/build_profiles.sh daily-rx-only-novoice daily-rx-only && make stack-check   # firmware (part)
```

Each of `tests/gateway`, `tests/home_station` and `tests/station_map` must run in its own pytest process (K13).

## 4. Branch protection and default branch: NOT APPLIED (refused)

Tried on 2026-12-15 through the GitHub REST API from this session:

| Request | Result |
|---|---|
| `GET /repos/…` | the account has `admin` permission on the repository |
| `PATCH /repos/…` `default_branch=main` | **HTTP 403** "Repository settings writes are not permitted through this proxy." |
| `PUT /repos/…/branches/develop/protection` | **HTTP 403** "Write access to this GitHub API path is not permitted through this proxy." |
| `GET /repos/…/branches/main/protection` | HTTP 403 (not readable through the integration) |
| `GET /repos/…/rulesets` | `[]` (no rulesets) |

No workaround was used: no force push, no branch deletion, and no renaming of branches to imitate a default. The owner applies these in **Settings**:

1. **General → Default branch:** `main`. It is at `5be7a85`, the accepted baseline, and CI on it was green.
2. **Branches → Add branch ruleset**, for `main` and `develop`:
   - require a pull request before merging, with 0 required approvals (a single maintainer);
   - require status checks to pass: the six checks in §3;
   - block force pushes;
   - restrict deletions;
   - leave "bypass" off, or allow it for the owner only, for emergencies.
3. Optionally, a ruleset for `integration/*` and `release/*` that blocks force pushes and deletion only.

## 5. CI results on the integration branch

| Commit | Run | Result |
|---|---|---|
| `0946db6` … `b8ca09b` | several | failures being fixed (launcher, Windows library path, conftest clash) |
| `143e1d7` | 49421230726 | 11 green. `memory-and-docs` failed on 2 links to documents not yet written. `apps-arm64` failed: Codec 2 was not built. |
| `7bd84a4` | 49423932199 | everything else green. `memory-and-docs` failed (links to documents being written). `apps-arm64` failed (Codec 2). |
| `ba2f5d5` | 49425427985 | `apps-arm64` now green. `memory-and-docs` failed only on links to the Phase 16 deliverables written after it (this document among them). |

The final state is in [MASTER_CHECKLIST.md](MASTER_CHECKLIST.md) and in the PR to `develop`.

## 6. Artifacts (K7)

- **`firmware`** uploads `firmware-daily-rx-only-novoice`.
  - This is pre-existing behaviour, kept unchanged in Phase 16.
  - The image is RX-only and holds no stock codec bytes.
  - The repository is public, so signed-in users can download the artifact for the retention period.
  - Owner decision: keep it, or remove the upload step.
- **`long.yml`** uploads only JSON and Markdown records. Its `firmware-reproducibility` job uploads no image.
