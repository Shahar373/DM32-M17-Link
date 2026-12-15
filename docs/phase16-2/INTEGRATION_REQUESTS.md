# Phase 16.2: integration requests to other sessions

This session did not touch `firmware/`, overlays, build profiles, firmware diagnostics, the validation toolkit, memory
baselines or wire formats. Where application work needs something from those areas, it is written down here for the
owner (Phase 16.1 session, or the repository owner) instead of being changed.

| ID | To | Request | Why | Blocking? |
|---|---|---|---|---|
| IR16.2-1 | Phase 16.1 (firmware) | When the firmware job's evidence format changes, keep the artifact name `firmware-evidence` and the fields `image_bytes` / `image_sha256` | `tools/repo/firmware_evidence.py` and `tests/tools/test_ci_policy.py` (K7) read them | no |
| IR16.2-2 | Phase 16.1 | Do not re-add a firmware binary upload to `ci.yml`; `tools/repo/check_no_binaries.py` fails the job if an upload folder holds a firmware/archive extension (`.bin`, `.elf`, `.hex`, `.dfu`, `.uf2`, `.zip`, …) or any file with a NUL byte | K7 policy | no |
| IR16.2-3 | Phase 16.1 | If a location wire format changes (K10), tell this side: the Station Map validates events against its copy of the `m17link.location.v1` JSON schema (`station_map/m17link_station_map/schema/`), which would need a new version | apps follow the SDK | no |
| IR16.2-4 | Owner | Branch protection: add `windows-apps` as a required check on `develop` once it has been green for a week; this session did not change settings | K16 coverage | no |
| IR16.2-5 | Owner | Run [HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md) P1/P2 (24 h on a Pi 5) and W1–W6 (Windows PC) | K15, K16 hardware evidence | for "verified on hardware" only |
| IR16.2-6 | Phase 16.1 | The Gateway's serial lock directory defaults to its own state folder. If the firmware tooling (CPS, flashing scripts) adds a lock, use `m17link.devlock` with `/run/m17link` on Linux so all tools agree | N9 | no |
| IR16.2-7 | Owner / Phase 17 | Legacy Gateway tokens stop working 30 days after upgrade to schema v5 (K12). Release notes of the next release should say so | operators | no |

## Merge notes

- Files this branch changed that another session might also change: `.github/workflows/ci.yml` (new `windows-apps`
  job, `apps` steps, firmware/release evidence-only uploads), `tests/__init__.py` files (K13). On a conflict in
  `ci.yml`, keep both sides' jobs; keep the evidence-only upload.
- No change under `firmware/`, `core/` wire code, or `firmware/upstream.lock`.
