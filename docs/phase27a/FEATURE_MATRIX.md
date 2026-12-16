# Phase 27A feature matrix (BUILD: linked symbols; SIMULATION: screens)

| Feature | lean | lean-net | integration | daily | experimental | **preview (RC1)** | Evidence |
|---|---|---|---|---|---|---|---|
| M17 voice + packet, KISS, TX guard | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | BUILD (preservation matrix) |
| Codec 2 3200 / 1600 | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | BUILD |
| Analog FM, DMR | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | BUILD |
| GPS, crash reporting | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | BUILD |
| Hebrew | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | BUILD, SIMULATION |
| Home E.3 | – | – | – | – | – | ✔ | BUILD (`e3_linked`), SIMULATION |
| Messenger V2 | – | – | – | – | ✔ | ✔ | BUILD |
| M17 screen (Hub 8) | – | – | – | – | – | ✔ | BUILD (`menu_linked`), SIMULATION |
| Boot screen A | – | – | – | – | – | ✔ | BUILD (`boot_linked`) |
| Audio Test (level) | – | – | – | – | – | 3 | BUILD (`m17a_atest_screen`, `m17l_adiag_*`) |
| Device diagnostics (level) | – | – | – | – | – | 2 | BUILD (`m17l_devdiag_screen`) |
| Section 53 (Audio Test telemetry) | – | – | – | – | – | ✔ | BUILD (`ui_m17a_atest_kv`) |
| Network services (web, rigctl, SNMP) | – | – | ✔ | ✔ | ✔ | – (as Lean) | BUILD |

"–" = not linked. The evaluation configurations A–F are in BUILD_MATRIX.md.
