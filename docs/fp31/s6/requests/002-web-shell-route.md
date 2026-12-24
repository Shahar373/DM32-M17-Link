<!-- SPDX-License-Identifier: MIT -->
# 002 (to S4): register the lab page in the web shell

**Files:** `gateway/frontend/src/App.tsx`, the navigation list.

**Change:** a lazy route `/lab` rendering `features/lab` (default export `LabPage`), and a navigation item
"מעבדת RF ומפה", visible to viewers. The page uses the existing `api` client and carries its own Hebrew catalog
(`features/lab/he.ts`), as HEBREW_UX describes. Its write buttons are refused by the server for a viewer; hide them by
role if the shell exposes it.

**Why:** the shell and navigation are S4's. **Contract:** C15, HEBREW_UX.

**Test that shows it:** `tools/station_map/lab_screens.mjs` runs the page in the development harness; after
registration, point it at the shell's `/lab`.
