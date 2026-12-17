# Vehicle gateway changelog

## 0.1.0 (unreleased, branch `feature/gateway`)

**Gateway package `m17link_vgw`:**

- Configuration, SQLite storage and event bus.
- Radio abstraction with four backends: simulator, Pluto, split SDR and DM32 serial.
- TX gate and half-duplex scheduler.
- Messages, voice messages, locations and Telegram (including live location).
- System and network monitoring.
- REST + WebSocket API.
- CLI: `run`, `sim`, `check-config`, `token`, `backup`, `migrate`.

**Other parts:**

- Web app (`gateway/frontend`): React + TypeScript + Vite + Tailwind PWA, 10 screens, English and Hebrew (RTL),
  offline map.
- Tests (`gateway/tests`): unit, integration and browser tests, plus an endurance run on the development host.
- Raspberry Pi deployment (`gateway/deployment`):
  - release builder;
  - inspect / check-deps / install / configure / start / stop / status / upgrade / backup / rollback / uninstall;
  - systemd units and a backup timer.
- CI: `.github/workflows/gateway-ci.yml` (path-filtered).
- Documentation:
  - architecture, safety, reuse matrix, API;
  - DM32 contract and firmware hand-off;
  - hardware validation matrix;
  - Hebrew installation and operator guides, Hebrew engineering report.
