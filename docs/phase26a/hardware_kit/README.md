<!-- SPDX-License-Identifier: MIT -->
# Phase 26A hardware validation kit

For the owner, when they choose to test on their own equipment. **Nothing in this kit has been run**: Phase 26A had no
hardware access, so every result is NOT TESTED until the owner fills it in.

| File | What |
|---|---|
| [CHECKLIST.md](CHECKLIST.md) | Every test, groups A to I, with steps and the expected result |
| [results_form.html](results_form.html) | Offline form (English and Hebrew, dark and light): fill in, then **Export JSON** |
| [results_template.json](results_template.json) | The exported JSON's shape, all NOT TESTED |
| [results_template.csv](results_template.csv) | The same as a spreadsheet (UTF-8 with BOM, so Excel shows the Hebrew) |
| [catalog.json](catalog.json) | The source of the four files above |

The full plan, the safety rules and the order of the groups: [../HARDWARE_VALIDATION_PLAN.md](../HARDWARE_VALIDATION_PLAN.md).

## Results fields

Each result has: `test_id`, `group`, `title`, `firmware_identity`, `date`, `expected`, `observed`, `result`
(`PASS`, `FAIL` or `NOT TESTED`), `notes`, `snapshot` (the collector's snapshot file for that test, where one applies).
The file's `schema` is `m17link.hwkit.results.v1` and its `kind` is `HARDWARE`.

## Safety

- No test transmits. Groups B, C, F and H are watched with the SDR (G1) to confirm it.
- The kit never flashes the radio, writes its flash or changes a setting. Installing a diagnostics build is the
  owner's own step, outside this kit.
- The form sends nothing and stores nothing: the results leave the page only in the JSON file you save.

## Changing the tests

Edit `catalog.json`, then run:

```bash
python tools/device-diagnostics/make_kit.py
```

`tests/device_diagnostics/test_hwkit.py` checks that the generated files are current, that the form is offline and
that no test asks for a transmission, a flash or a write.
