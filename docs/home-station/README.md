# M17Link Home Station (Phase 14A)

A Raspberry Pi 5 appliance that receives M17 text messages and shows them on a local dashboard, without a Windows
laptop. Two profiles:

* **Profile A: receive-only (default).** An SDRplay RSP1A/RSP1B through the existing SDR receiver
  (`sdr/m17link_sdr`). Optional Telegram forwarding is done by the receiver's own bridge, with its own allow-list.
* **Profile B: gateway.** The existing M17Link Gateway (`gateway/`) with a DM32. The home station reads it with a
  gateway **viewer** token and never sends or transmits anything.

The home station never transmits RF, never asks for radio TX authorization, and never restores TX authorization
after a reboot or a service restart. It has no TX code path.

**Try it now, offline.** No hardware and no network needed. Everything shown is labelled SIMULATED.

```bash
python3 -m venv .venv && .venv/bin/pip install -r home_station/requirements.txt
```

```bash
PYTHONPATH=home_station:gateway:sdr:host/sdk/python:tools .venv/bin/python -m m17link_home demo
```

Open the printed URL and paste the printed admin token.

| Document | What it covers |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Components, reuse matrix, data flow, processes, states |
| [HARDWARE_SUPPORT.md](HARDWARE_SUPPORT.md) | SDRplay / Pluto / USB findings, driver stacks, what was and was not tested |
| [RASPBERRY_PI_INSTALL.md](RASPBERRY_PI_INSTALL.md) | Installing, upgrading, rolling back and uninstalling on the Pi |
| [SYSTEMD.md](SYSTEMD.md) | The units, restart policy, watchdog, resource limits, hardening |
| [SECURITY.md](SECURITY.md) | Threat model, roles, tokens, network exposure, redaction |
| [TAILSCALE.md](TAILSCALE.md) | Reaching the dashboard remotely without opening router ports |
| [BACKUP_RESTORE.md](BACKUP_RESTORE.md) | Backups, verification, rotation, restore, secrets |
| [PERFORMANCE.md](PERFORMANCE.md) | Measured results and how to reproduce them |
| [24H_SOAK.md](24H_SOAK.md) | The 24-hour soak the operator runs on the Pi |
| [KNOWN_ISSUES.md](KNOWN_ISSUES.md) | Limitations and open issues |
| [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) | Changes needed in other components (not made here) |
| [HANDOFF.md](HANDOFF.md) | State of the work, how to continue, test commands |
| [REPORT_HE.md](REPORT_HE.md) | Final report, in Hebrew |

Screenshots of the dashboard (simulated demo data) are in
[../development/ui-previews/home-station/index.html](../development/ui-previews/home-station/index.html).
