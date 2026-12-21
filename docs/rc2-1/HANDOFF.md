<!-- SPDX-License-Identifier: MIT -->
# Hand-off: RC2.1 handheld experience and diagnostics

- Branch and last commit: `feature/rc2-1-handheld`; PR → `develop` (not merged). The commit and SHA256 are in the PR.
- Done:
  - BUILD: `m17link-preview-rc21`, 0 warnings, stack gate ok, ui free 620 B against a 608 B floor.
  - SIMULATION: 20 `run-m17*` suites; 18 screens, 10 of them also in Hebrew.
  - HOST: unit test `m17l_apps_rc21_unit` and pytest preview/stack/memory sets.
- Not done or blocked:
  - Every hardware check, see [PHYSICAL_VALIDATION.md](PHYSICAL_VALIDATION.md).
  - Runtime heap minimum.
  - Remote reception report: there is none in the protocol.
  - PR #42 boot overlay: not included.
- Tests run and results:
  - `make run-m17l-rc21`, `run-m17l-role`, `run-m17l-rc1` and the other 17 `run-m17*` suites: all pass.
  - `ctest`: 25/25.
  - `pytest tests/tools/test_stack_gate.py tests/memory/test_profile_feature_switches.py tests/preview tests/home-e3 tests/messenger-ui tests/datavoice/test_firmware_contract.py tests/firmware_validation`: all pass.
- Contracts changed: none. No new on-air protocol, storage format or host API. `m17l_msg_t.tok` now also carries
  reception data on received entries. It is still RAM only.
- Integration requests: when PR #42 merges, rebuild this profile with overlay 1675 and remeasure.
- Hot files touched:
  - `firmware/scripts/build_profiles.sh` and `firmware/stack_floors.json`: new profile only.
  - `firmware/apps/m17l_apps.{c,h}` and `m17l_msgr.c`: behind `M17L_RC21`.
  - `m17link_ui.c`.
- Hardware checks needed: [PHYSICAL_VALIDATION.md](PHYSICAL_VALIDATION.md), above all RSSI timing (16) and PTT
  priority (13).
- Next step: the operator runs the checklist on one radio, then the owner decides whether RC2.1 joins the RC2 line.
