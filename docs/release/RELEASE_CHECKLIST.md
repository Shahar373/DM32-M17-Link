# Release checklist

Use with [RELEASE_PROCESS.md](../development/RELEASE_PROCESS.md). Tick each line in the release PR; a line that
cannot be ticked is written down as a known issue with the owner's decision.

## Software

- [ ] CI green on the release branch: `linux`, `gateway`, `apps (3.11)`, `apps (3.12)`, `apps-arm64`,
      `memory-and-docs`, `firmware`, `windows-*`, `sanitizers`
- [ ] `python -m pytest -q tests/system`: 35 scenarios pass
- [ ] Shipped firmware profiles built twice from a clean tree with identical SHA-256
      (`firmware/lean/build_lean.sh --twice …`), with no uncommitted changes (`modified tracked files: 0`)
- [ ] Stack gate passes; no floor lowered without a stack report
- [ ] Memory report regenerated; every change against the last release explained
- [ ] RX-only images: TX stub check passes (`build-checks.txt`)
- [ ] `firmware/upstream.lock` unchanged, or its change reviewed in its own PR
- [ ] `python tools/repo/check_links.py` reports 0 broken links
- [ ] No secrets: `git grep -nE "bot[0-9]{6,}:|m17hs_[A-Za-z0-9]{20}|BEGIN (RSA|OPENSSH) PRIVATE"` is empty
- [ ] CHANGELOG, STATUS, ROADMAP and the Hebrew report updated

## Hardware (rows required for this release in HARDWARE_VALIDATION_MATRIX.md)

- [ ] Each required row PASS, with the issue that records it
- [ ] Rows not required are listed as NOT VERIFIED in the release notes

## Distribution

- [ ] No firmware image attached to a GitHub release; images go to the operator only
- [ ] Tag created by the owner on `main`; `main` merged back into `develop`
