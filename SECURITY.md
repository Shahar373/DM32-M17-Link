# Security policy

## Reporting

Report a vulnerability privately through GitHub's
[security advisory form](https://github.com/Shahar373/DM32-M17-Link/security/advisories/new). Please do not open a
public issue. Include the component, the version or commit, and the steps. Do not include real tokens or
personal data. You will get an answer as soon as the single maintainer can; this is a volunteer project.

## Supported versions

Only the newest `develop` and `main` are maintained. There are no releases yet.

## Scope and design principles

| Area | Principle |
|---|---|
| Radio transmission | Never automatic. Every transmission needs the operator's action on the radio or an explicit authorization in the gateway. RX-only profiles block TX in code. Airband and broadcast-FM TX is never possible |
| Telegram | Bot tokens live in files outside the repository with mode 0600; never in configuration that is committed, logs or diagnostics exports. Tests use a mock API only |
| Web dashboards (gateway, Home Station, Station Map) | Bound to loopback by default; token authentication (hashed, PBKDF2 in the gateway); Host and Origin allow-lists; CSP without inline scripts; no external resources |
| Location | Sharing off after every reboot; coarse by default; export only after explicit confirmation; no position derived from RSSI |
| Encryption | Not implemented. Phase 17 is a design only ([PHASE17_SECURITY_DESIGN.md](docs/planning/PHASE17_SECURITY_DESIGN.md)). Encrypted transmission may be illegal on amateur bands |
| Supply chain | The firmware's upstream is pinned (`firmware/upstream.lock`) and never updated automatically. CI workflows use least-privilege `permissions` |

## Known limitations

See [docs/phase16/KNOWN_ISSUES.md](docs/phase16/KNOWN_ISSUES.md). The project has had no external security audit.
