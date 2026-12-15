# Phase 16.1 master checklist (persistent; survives context loss)

Branch `fix/firmware-stabilization` from `develop` @ `4f93987`. Software only: nothing flashed, no serial device
opened, no RF.

| # | Item | State |
|---|---|---|
| 0 | Branch, toolchain (csky-elf-gcc 14.2.0, digest-checked), RadioFoundry pin fetched | in progress |
| A | Baseline audit: profiles, features, overlays, tasks, memory ownership | todo |
| B | Stack analysis: margins, method limits, improvements | todo |
| C | Runtime stack instrumentation (read-only, bounded) | todo |
| D | Memory optimisation, measured | todo |
| E | UI regression (simulator), gallery | todo |
| F | Reproducibility (5 profiles, two clean checkouts) | todo |
| G | Windows validation toolkit `tools/firmware-validation/` | todo |
| H | External flash audit (read-only) | todo |
| T | Tests run and recorded | todo |
| R | Reports (HE + EN), PR to develop | todo |
