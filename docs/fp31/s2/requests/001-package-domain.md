<!-- SPDX-License-Identifier: MIT -->
# 001 (to S4): ship `m17link.domain`

- File: `host/sdk/python/pyproject.toml`
- Change: `packages = ["m17link", "m17link.telemetry", "m17link.domain"]`. Also make sure the gateway's vendored copy includes `m17link/domain/`.
- Why: an installed SDK would not contain the CPS logic the router imports.
- Contract: C8. Test: `pip wheel host/sdk/python`, then `import m17link.domain.validate` from the wheel.
