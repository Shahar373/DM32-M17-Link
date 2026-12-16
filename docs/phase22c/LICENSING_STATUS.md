<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: licensing status

Unchanged from Phase 22B ([docs/phase22b/LICENSING_REVIEW.md](../phase22b/LICENSING_REVIEW.md)). This phase adds no
codec code and no third-party code.

| Component | License | Status |
|---|---|---|
| `m17l_atest.c/.h`, `m17link_atest_ui.c`, `m17l_atest_sim.c`, overlay 1300, the lab and test additions | MIT (this repository) | new, SPDX headers |
| `m17l_adiag.c/.h` (engine, extended) | MIT | unchanged license |
| c2fx 1.0.0 (3200), linked at level 3 | MIT; its 3200 LSP table values come from Codec 2 (LGPL-2.1) | **open**: an MIT grant was requested upstream (c2fx NOTICE, 30 November 2026), with no answer recorded. Not re-checked online in this phase. |
| c2x1600 (1600) | MIT (this repository) | grids defined by formula, no copied table |

The Audio Test at level 3 links the same c2fx objects a voice build already links, with no new exposure. Level 1 and 2
link no codec. The Phase 22B "formula 3200" path (the table as two uniform grids) remains the fallback if the grant is
refused. Nothing in this phase publishes a firmware image.
