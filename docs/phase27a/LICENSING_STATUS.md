# Licensing status (SOURCE REVIEW)

Unchanged from Phase 22C ([../phase22c/LICENSING_STATUS.md](../phase22c/LICENSING_STATUS.md)). Phase 27A adds no codec
and no third-party code; its new files are MIT with SPDX headers.

| Component | Licence | Status |
|---|---|---|
| Phase 27A files (overlay 1500, tools/phase27a, docs, the M17 screen rows) | MIT | new |
| Audio Test, Device diagnostics, Preview UI | MIT | from PRs #16–#18 |
| c2fx 1.0.0 (3200), linked in RC1 by the Audio Test level 3 and by M17 voice | MIT; its 3200 LSP table values come from Codec 2 (LGPL-2.1) | **open**: MIT grant requested upstream (30 November 2026), no answer recorded; not re-checked online in 27A |
| c2x1600 | MIT | formula grids |
| RadioFoundry (pinned) | its own licence | unchanged pin |

Consequence: the RC1 image is for the owner's private evaluation only. **No image is published** (no release, no
public asset, nothing in git); the package carries build instructions instead (PACKAGE_MANIFEST.md).
