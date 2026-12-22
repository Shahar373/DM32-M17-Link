# System architecture

How the parts fit together in Field Preview 2.1 (2026-12-22). What each part can do and how far it is proven: [FEATURE_MATRIX](../field-preview-2.1/FEATURE_MATRIX.md).
Inside the parts: [core, KISS, Studio](ARCHITECTURE.md) · [vehicle gateway](../../gateway/README.md) · [Station Map](../station-map/) ·
[Home Station](../home-station/). Data paths: [DATA_FLOW](DATA_FLOW.md).

```
 Radio A: DM-32UV, field handheld (SHAHAR-1)
 RadioFoundry + M17Link: voice, messages, position, TX guard
        |
        |  M17 over the air, not encrypted
        |
   +----+-----------------------------+
   |                                  |
 RSP1B receiver                  Radio B: DM-32UV (SHAHARG1)       ADALM-Pluto
 receive only                    USB cable, KISS                   transmit + receive
 IN USE TODAY                    NOT RUN ON HARDWARE               NOT RUN with the gateway
   |                                  |                                 |
   +----------------+-----------------+---------------------------------+
                    |   one of them, chosen in the configuration
                    v
        Vehicle gateway (Raspberry Pi 5, port 8480)
        backend -> core -> SQLite (schema 7), recordings
                    |-- web application, English / Hebrew (login; reached through Tailscale)
                    |-- Telegram, own bot, configured routes only
                    '-- map: offline tiles; streets only if configured and chosen

 Separate programs, each optional
   m17link_sdr       receiver with a Telegram notice (Windows, Linux)
   Station Map       port 8417, positions from files or named sources
   Home Station      port 8020, dashboard with its own receiver or a gateway's data
   Studio, CPS files, audio lab, analyzers, preflight      on a PC
   Phase 10 gateway  port 8017, older; the vehicle gateway uses its KISS adapter
```

## Layers and who depends on whom

| Layer | Code | Depends on |
|---|---|---|
| M17 frames, FEC, packets | `core/` (C) | nothing |
| KISS and computer SDK | `host/kiss`, `host/sdk/python` | `core` |
| Firmware | pinned RadioFoundry + `firmware/overlays` + `firmware/rf_tree` + `firmware/apps` | same message formats as the SDK, checked with shared vectors |
| SDR | `sdr/m17link_sdr` | `core` |
| Vehicle gateway | `gateway/vgw` | SDR package, SDK, the Phase 10 KISS adapter, the MBTiles reader of Station Map |
| Station Map, Home Station | `station_map`, `home_station` | SDK; Home also reads a gateway's API |
| Research | `research/`, `tools/audio-lab`, `datavoice/` | never imported by firmware or gateway production code (`tests/audio-lab/test_fp21.py` checks the audio part) |

## Firmware composition

- `build_profiles.sh` holds every profile and the list of features that must be linked.
- Overlays change RadioFoundry's files, once per tree. Files of our own live in `rf_tree` and `apps` and are copied on every run. An overlay that touches one of
  them stops the build.
- FP2 = `m17link-preview-rc2-fp2`. FP2.1 = the same plus `CONFIG_M17LINK_FP21`. [Details](../field-preview-2.1/FIRMWARE.md).
- Kept settings: one record, version 4, one key in RadioFoundry's journaled settings area.

## Rules that hold across the parts

| Rule | Where it is enforced |
|---|---|
| Nothing transmits because it was configured or restarted. Arming is asked again each time | radio: `m17link_tx_guard`, "Host TX?"; gateway: `radio/txgate.py` |
| Permission to transmit and to share a position is never stored | firmware record has no field for it; gateway keeps arming in memory |
| An unknown outcome is said and not repeated | `DELIVERY_UNKNOWN`, `UNCERTAIN` (Telegram) |
| "Sent" is not "received" | "delivered" needs a receipt from the other station |
| Link, data, station heard, position age, telemetry age and permission are separate values | `/api/v1/readiness`, station card |
| A device belongs to one process | device locks |
| The browser reaches only the gateway, and map hosts that were configured | content security policy |

## Trust boundaries

| Boundary | What crosses | Protection |
|---|---|---|
| Radio link | everything on the air | none: a callsign is not authentication, and nothing is encrypted |
| Web | status, messages, positions, commands | login tokens, local address, private Tailscale; never a public port |
| Telegram | what the routes allow | bot token in a file, allowed users |
| USB cable of radio B | KISS frames | the data line is also the PTT line: quiet-line rule, watchdog, supervised start |

## Services on the Pi

| Unit | Manager | User |
|---|---|---|
| `m17link-rsp1b-rx.service`, `m17link-dm32.service` | the operator's (`systemctl --user`); they exclude each other | the operator |
| `m17link-vgw.service`, its backup timer | system | `m17gw` |
| `m17link-gateway.service` (Phase 10), Station Map, Home Station | system | their own |

System units must name an unprivileged user and carry the full hardening list. User units must not name one, and have their own checks
(`tests/tools/test_systemd_units.py`).
