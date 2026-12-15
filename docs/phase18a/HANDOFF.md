# Hand-off: Phase 18A (persistent storage research)

- **Branch and last commit:** `claude/eager-fermat-viiazy` (from develop @ `237bc1c`); PR → `develop` (number in the
  PR list; left open for independent review, not merged by this session).
- **Done (labels):**
  - STATIC ANALYSIS: data-flash ownership map, 26 regions, no documented free range; corrections (0x70B000 is
    RadioFoundry's reserve), new gaps and contradictions (FLASH_OWNERSHIP.md, REPOSITORY_AUDIT.md, FLASH_GEOMETRY.md).
  - SYNTHETIC: offline read-only backup analyzer + Windows/Linux launchers + Hebrew guide (BACKUP_ANALYZER*.md).
  - SIMULATION: log-structured record store `m17s` ("M17P"), data model `m17m`, NOR simulator, campaigns: 10,005
    power cuts, 10,000 restarts, 2,000 corruptions, 3 × 100,000 operations, 15 named scenarios, capacity fills;
    all pass, also under ASan/UBSan (RECOVERY_TESTS.md, STRESS_TESTS.md).
  - CALCULATION: capacity model 16 KiB–4 MiB, cross-checked against the fills (CAPACITY_MODEL.md).
  - BUILD: C-SKY cross-compile, about 10 KB code, 716 B static RAM, worst stack 1.7 KB (MEMORY_BUDGET.md).
  - Dashboard (STORAGE_DASHBOARD.html), REPORT_HE.md.
- **Not done / blocked:** no physical area (needs owner + RadioFoundry, IR-18A-2); nothing on hardware; Windows
  launcher not run on Windows; NOP of the fitted flash unknown.
- **Tests run:**
  - `cmake -S research/storage -B b -DM17S_SANITIZE=ON && cmake --build b && ctest --test-dir b` → 7/7
  - `python -m pytest -q tests/storage` → 19 passed
  - campaigns: `research/storage/results/*.txt` (commands in RECOVERY_TESTS.md / STRESS_TESTS.md)
- **Contracts:** new, research only: container `M17P` v1, data model `m17m@0.1` (MESSAGING_INTERFACE.md). No existing
  contract changed.
- **Integration requests:** INTEGRATION_REQUESTS.md (CI job, physical area, RFKV keys, upstream clarifications,
  doc fixes, Session 2 review, Session 3 scheduling, storage task).
- **Hot files touched:** none (no shared root docs, no firmware, no CI).
- **Hardware checks before "validated":** HARDWARE_VALIDATION_PLAN.md stages 0–3.
- **Next step:** owner decision on IR-18A-2; Session 2 review of `m17m@0.1`; datasheet NOP check.

## Regenerating

```bash
python3 tools/storage-analysis/ownership.py            # research/storage/ownership_map.json
python3 tools/storage-analysis/ownership.py --md       # docs/phase18a/FLASH_OWNERSHIP.md
python3 tools/storage-analysis/capacity_model.py       # research/storage/results/capacity_model.json
python3 tools/storage-analysis/embedded_size.py --toolchain <csky-elf>/bin
python3 tools/storage-analysis/make_dashboard.py       # docs/phase18a/STORAGE_DASHBOARD.html
```
