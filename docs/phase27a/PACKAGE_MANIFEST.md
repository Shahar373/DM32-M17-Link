# Preview 1 RC1 evaluation package: manifest (HOST)

Made by `python tools/phase27a/make_package.py [--evidence FILE] [--image PATH] [--zip]` into `build/package/` (git-ignored). Nothing
from it is committed or published.

```
M17Link-Preview-1-RC1/
├── README_FIRST_HE.md  RELEASE_NOTES_HE.md  COMPATIBILITY_HE.md  PRE_INSTALL_CHECKLIST_HE.md
├── BACKUP_VERIFICATION_HE.md  RECOVERY_HE.md  POST_INSTALL_TESTS_HE.md  KNOWN_ISSUES_HE.md
├── BUILD_MANIFEST.json      rc1_source_commit and the expected image (name, bytes, SHA-256) from the final-build
│                            evidence, RadioFoundry pin, toolchain, make variables, sizes, image_included,
│                            flashing_tool_included=false, public_release=false; rehearsal_matrix (history, labelled)
├── SHA256SUMS.txt           every file in the package
├── checksums/SHA256SUMS.txt the same
├── firmware/                FINAL_BUILD_EVIDENCE.json, VERIFY_RC1_IMAGE.bat, HOW_TO_BUILD_PRIVATELY.md; the image only
│                            with --image, and only when it matches the evidence (else nothing is written, exit 1)
├── build-kit/               build_rc1.sh (WSL 2 / Linux), README_BUILD_RC1_HE.md, FINAL_BUILD_EVIDENCE.json, VERIFY_RC1_IMAGE.bat
├── diagnostics/             device-diagnostics (read-only tool, Windows launchers), examples (6 SYNTHETIC reports)
├── validation/              VALIDATION_CHECKLIST_HE.md, validation_form.html (offline, JSON export), the plan
├── screenshots/             index.html (selector), gallery.pdf, png/ (48 frames), NAVIGATION_MAP.md
├── reports/                 the Phase 27A reports, the dashboard, data/*.json
└── documentation/           USER_GUIDE_HE.md, RECOVERY.md, READINESS_KIT.md, dm32_identity.json, compatibility
```

- Without an image: 162 files. With the RC1 image: 163. The image is identified by the final-build evidence
  (`data/final_build_1579c0ed48ab.json`): an image whose SHA-256 or size differs is refused, and there is no option to
  accept another hash. The rehearsal matrix (`data/rc1_matrix.json`, source `d510b66`, never pushed) is kept as history
  only (REPRODUCIBILITY.md).
- **Licence**: the image links c2fx (Codec 2 3200 table licence unresolved). The transferable ZIP carries no image; an
  image is added only by the owner, to the owner's own copy, for private evaluation (LICENSING_STATUS.md).
- **No flashing launcher**: the generator refuses to finish if a `.ps1` or a flash-named `.bat` is in the package.
  Installation stays a separate, manual, owner-only step (`docs/hardware/READINESS_KIT.md` §5).
- Source documents: `docs/phase27a/package/` (Hebrew).
