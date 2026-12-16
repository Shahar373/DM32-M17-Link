# Phase 27A memory report (BUILD)

Generated from `data/rc1_matrix.json`. Sizes from the linker map of each configuration.

## RC1 (`m17link-preview`, configuration D)

| | Used | Total | % | Free | After the reserve | Planning target |
|---|---|---|---|---|---|---|
| Flash | 697,356 B | 901,120 B | 77.39 % | 203,764 B | 170,996 B (reserve 32 KiB) | ≤ 82 %: yes |
| RAM | 175,888 B | 211,456 B | 83.18 % | 35,568 B | 27,376 B (reserve 8 KiB) | ≤ 85 %: yes |

`.data` 1,032 B, `.bss` 120,756 B. Audio Test pool `at_pool` 8192 B (.bss).

## What each module costs (against A, the Phase 25B Preview)

| Config | Δ flash | Δ RAM |
|---|---|---|
| B | +15,692 B | +9,136 B |
| C | +9,148 B | +1,416 B |
| D | +26,028 B | +10,568 B |
| E | +20,824 B | +1,944 B |
| F | +23,332 B | +10,344 B |

Against `m17link-lean`: RC1 adds +53,288 B flash and +11,304 B RAM. The full Audio Test's RAM is mostly its 8192 B pool; the diagnostics are mostly flash (formatters and the Device info screen).

## Budgets

- Mandatory: ≥ 32 KiB flash and ≥ 8 KiB RAM left: **met by every configuration**.
- Planning targets ≤ 82 % flash and ≤ 85 % RAM: **met by RC1 (D)** and all Preview configurations.
- No budget, reserve or floor was changed to pass.
