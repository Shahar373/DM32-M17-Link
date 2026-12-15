# Phase 16.2: application architecture and dependency matrix

## Components

```mermaid
flowchart LR
  subgraph PC["Operator PC (Windows / Linux)"]
    Studio["Studio (PySide6)\nstart page = service manager"]
    Launch["tools/apps/m17link_apps.py\nwindows/*.bat"]
    Browser["Browser"]
  end
  subgraph Pi["Raspberry Pi (or the same PC in simulation)"]
    GW["Gateway :8017\nFastAPI + SQLite"]
    HS["Home Station :8020\nFastAPI + SQLite"]
    RX["SDR receiver worker\n(receive-only)"]
    MAP["Station Map :8417\nFastAPI + SQLite + WS"]
  end
  Radio[("DM32 radio\n(serial, lock)")]
  SDR[("SDR\n(device lock)")]
  Launch --> Studio
  Studio -- "start / health / stop\n(own processes only)" --> GW & HS & MAP
  Studio -- "open page (#token=)" --> Browser
  Browser --> GW & HS & MAP
  GW -- "serial (operator-authorised TX only)" --> Radio
  RX -- "session logs + status file" --> HS
  RX --- SDR
  HS -- "m17link.location.v1 (POST /api/v1/events)" --> MAP
  GW -. "pagination (IR-4)" .-> HS
```

In simulation every arrow to hardware is replaced: the Gateway uses a simulated radio, the Home Station a
simulated receiver and mock Telegram, the Station Map synthetic stations.

## Dependency matrix (Python packages and native libraries)

| | fastapi/uvicorn | pydantic | websockets | pyserial | numpy | PySide6 | libm17link | libcodec2 | imports from |
|---|---|---|---|---|---|---|---|---|---|
| Gateway | ✓ | ✓ | – | ✓ | – | – | ✓ (SDK) | voice scenario | SDK |
| Home Station | ✓ | ✓ | – | – | – | – | via Gateway | – | Gateway, SDK, SDR (session format) |
| Station Map | ✓ | – | ✓ | – | – | – | – | – | – |
| SDR receiver | – | – | – | ✓ | ✓ | – | ✓ | – | SDK |
| Studio | – (checks them) | – | – | – | ✓ (research tabs) | ✓ | ✓ | – | SDK; starts the three services |
| Launcher | – | – | – | – | – | optional | optional | – | Studio `services.py` |

## Data stores

| Store | Engine | Schema version (16.2) | Migration |
|---|---|---|---|
| Gateway | SQLite WAL | 5 (`api_tokens.legacy_grace`, K12) | automatic, forward only; backups from v4 restore and migrate |
| Home Station | SQLite WAL | 2 (unchanged) + read index `messages_src_fwd` (no version change, rollback-safe) | automatic |
| Station Map | SQLite WAL | 3 (`stations.archived`, K18) | automatic; v2 databases gain the column |

## Ports

| Port | Service | Bind | Who may use another port |
|---|---|---|---|
| 8017 | Gateway | 127.0.0.1 | Studio simulation, `--port` |
| 8020 | Home Station | 127.0.0.1 | same |
| 8417 | Station Map | 127.0.0.1 | same |
| 18017/18417/18020 | `pi_validation.py --simulated` | 127.0.0.1 | `--ports` |
