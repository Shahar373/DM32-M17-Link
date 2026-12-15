<!-- SPDX-License-Identifier: MIT -->
# Integration requests (Phase 16.1 → files owned by Phase 16.2 or the maintainer)

Phase 16.1 stayed inside `firmware/`, `tools/firmware-validation/`, `tests/firmware_validation/`, `docs/phase16-1/`
and `docs/development/ui-previews/phase16-1/`. The changes below need files that this session did not own. None of
them is needed for the firmware to build or for the tests to pass locally.

| # | Owner | File | Request | Why | Priority |
|---|---|---|---|---|---|
| IR1 | 16.2 (workflows) | `.github/workflows/*` | Add a job that runs `python -m pytest -q tests/firmware_validation` in its own pytest process (stdlib only; one test compiles the C formatter with the host `cc` and skips without it) | The toolkit's parser and allowlist are otherwise unchecked in CI | High |
| IR2 | 16.2 (workflows) | firmware CI job | Keep running `make -C firmware/_work/pr/tests/host run` after overlays (it now includes `m17lStackViewTest`) | Host test of the new view section | High |
| IR3 | 16.2 (workflows) | firmware CI job | Run `python3 tools/firmware-validation/feature_matrix.py` after the profile build; fail on exit 1 | Feature preservation as a gate, not only a document | Medium |
| IR4 | Maintainer | `STATUS.md` | Firmware row: "stack headroom ui 640 B / dmrrf 396 B (STATIC); `m17_stack` view section (NOT HARDWARE VERIFIED)" | Status is not ours to edit | Medium |
| IR5 | Maintainer | `CHANGELOG.md` | One entry for Phase 16.1 (stack margin overlay 0600, stack view overlay 0601, two RAM savings, toolkit) | Same | Low |
| IR6 | 16.2 (Studio) | Studio diagnostics view | Optionally show `m17_stack` (`stk.<task>=<free>`, `warn_tasks`, `valid`) from the debug link. Format: [RUNTIME_DIAGNOSTICS.md](RUNTIME_DIAGNOSTICS.md) | Operator visibility | Low |
| IR7 | Maintainer | `firmware/stack_floors.json` consumers | The floors were raised to the new measurement (strengthening only). If a later branch lowers the ui or dmrrf stack, the gate fails by design | Awareness | Info |
