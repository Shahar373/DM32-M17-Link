# Preview 1 RC1 evaluation package: manifest (HOST)

Made by `python tools/phase27a/make_package.py [--image PATH] [--zip]` into `build/package/` (git-ignored). Nothing
from it is committed or published.

```
M17Link-Preview-1-RC1/
├── README_FIRST_HE.md  RELEASE_NOTES_HE.md  COMPATIBILITY_HE.md  PRE_INSTALL_CHECKLIST_HE.md
├── BACKUP_VERIFICATION_HE.md  RECOVERY_HE.md  POST_INSTALL_TESTS_HE.md  KNOWN_ISSUES_HE.md
├── BUILD_MANIFEST.json      source commit, RadioFoundry pin, toolchain, make variables, sizes, recorded image SHA-256,
│                            image_included, flashing_tool_included=false, public_release=false
├── SHA256SUMS.txt           every file in the package
├── checksums/SHA256SUMS.txt the same
├── firmware/                HOW_TO_BUILD_PRIVATELY.md; the image only with --image (an image you built yourself)
├── diagnostics/             device-diagnostics (read-only tool, Windows launchers), examples (6 SYNTHETIC reports)
├── validation/              VALIDATION_CHECKLIST_HE.md, validation_form.html (offline, JSON export), the plan
├── screenshots/             index.html (selector), gallery.pdf, png/ (48 frames), NAVIGATION_MAP.md
├── reports/                 the Phase 27A reports, the dashboard, data/*.json
└── documentation/           USER_GUIDE_HE.md, RECOVERY.md, READINESS_KIT.md, dm32_identity.json, compatibility
```

- Without an image: 141 files. With the locally built RC1 image: 142, and `image_matches_recorded` is checked against
  the build matrix (true for the image built from the recorded commit).
- **No flashing launcher**: the generator refuses to finish if a `.ps1` or a flash-named `.bat` is in the package.
  Installation stays a separate, manual, owner-only step (`docs/hardware/READINESS_KIT.md` §5).
- Source documents: `docs/phase27a/package/` (Hebrew).
