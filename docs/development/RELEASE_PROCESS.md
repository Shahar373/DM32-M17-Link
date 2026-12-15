# Release process

There are **no public releases** yet, and Phase 16 created none. Firmware images are never attached to GitHub
releases or published elsewhere by automation. This is the process for when the owner decides to cut one.

1. Branch `release/<version>` from `develop` (for example `release/0.4.0-alpha`).
2. Freeze: only fixes on the release branch.
3. Run the [release checklist](../release/RELEASE_CHECKLIST.md): CI green, reproducible firmware builds of the
   shipped profiles, stack gate, memory report, link check, the hardware rows required for this release marked PASS
   in the [hardware validation matrix](../release/HARDWARE_VALIDATION_MATRIX.md).
4. Update `CHANGELOG.md` (move "Unreleased" under the version) and `STATUS.md`.
5. PR `release/<version> → main`. After merge: tag `v<version>` on `main` (annotated, by the owner), then merge
   `main` back into `develop`.
6. Packages (Windows SDR package, gateway tarball) come from CI artifacts of the tagged commit; the owner decides
   where they go. The firmware image stays private to the operator unless the owner explicitly decides otherwise.

Version scheme: `MAJOR.MINOR.PATCH-alpha.N` until the first hardware-validated release of both directions.
