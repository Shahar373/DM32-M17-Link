# M17Link gateway

This folder holds two gateways:

| | Vehicle gateway (new) | Phase 10 gateway |
|---|---|---|
| Code | [`vgw/m17link_vgw`](vgw/m17link_vgw) | [`m17link_gateway`](m17link_gateway) |
| Radios | simulator, ADALM-PLUTO, split SDR (RSP1B RX + Pluto TX), DM32 over KISS | DM32 over KISS |
| Web app | [`frontend`](frontend) (React PWA, English/Hebrew) | built-in page |
| Extras | voice messages, live location, Telegram, offline map | Telegram |
| Tests | [`tests`](tests) (`python -m pytest -q gateway/tests`) | `tests/gateway` at the repository root |
| Deploy | [`deployment`](deployment) (`m17link-vgw.service`) | [`deploy`](deploy) (`m17link-gateway.service`) |

The rest of this page is about the **vehicle gateway**.

## Try it in 3 minutes (simulator: no radio, no internet, nothing transmitted)

From the repository root, on Linux or WSL with Python 3.11+ and Node 20+:

```bash
cmake -S . -B build && cmake --build build --target m17link_core
```

```bash
pip install -e host/sdk/python && pip install -r gateway/vgw/requirements.txt -r sdr/requirements.txt && pip install --no-deps -e gateway -e station_map -e gateway/vgw
```

```bash
gateway/scripts/build_frontend.sh
```

```bash
python -m m17link_vgw sim
```

Then open <http://127.0.0.1:8480>. In the simulator:

- Four simulated stations near Latrun move, send messages in Hebrew and English, report their batteries and
  positions, and send voice messages.
- Telegram is simulated: watch the *Telegram* screen.
- The *Simulator* screen injects faults: duplicates, invalid frames, out-of-order positions, a radio
  disconnect, the internet down.

**Options:**

| Option | Effect |
|---|---|
| `--port 8481` | listen on another port |
| `--data DIR` | keep the database in DIR (default `./vgw-sim-data`) |
| `--time-scale 4` | run the simulation four times faster |
| `--modem` | send every burst through the real M17 modem: IQ synthesis and decoding |
| `--auth` | require login and print an admin token |

**Voice messages** need `ffmpeg` with libopus and `libcodec2`. Without them, text and maps still work, and the
Voice Center says what is missing.

## Documentation

| Topic | Page |
|---|---|
| Architecture | [docs/architecture/ARCHITECTURE.md](docs/architecture/ARCHITECTURE.md) |
| Safety, security and privacy rules | [docs/architecture/SAFETY.md](docs/architecture/SAFETY.md) |
| What is reused from the repository | [docs/architecture/REUSE_MATRIX.md](docs/architecture/REUSE_MATRIX.md) |
| HTTP / WebSocket API | [docs/api/API.md](docs/api/API.md) |
| DM32 contract and firmware requests | [docs/integration/DM32_GATEWAY_CONTRACT.md](docs/integration/DM32_GATEWAY_CONTRACT.md), [FIRMWARE_HANDOFF.md](docs/integration/FIRMWARE_HANDOFF.md) |
| Proposals for other owners | [docs/integration/INTEGRATION_PROPOSALS.md](docs/integration/INTEGRATION_PROPOSALS.md) |
| Hardware validation status | [docs/hardware/HARDWARE_VALIDATION_MATRIX.md](docs/hardware/HARDWARE_VALIDATION_MATRIX.md) |
| Raspberry Pi installation (Hebrew) | [docs/hebrew/INSTALLATION_HE.md](docs/hebrew/INSTALLATION_HE.md) |
| Operator guide (Hebrew) | [docs/hebrew/OPERATOR_GUIDE_HE.md](docs/hebrew/OPERATOR_GUIDE_HE.md) |
| Endurance run (HOST measurement) | [docs/reports/ENDURANCE_HOST.md](docs/reports/ENDURANCE_HOST.md) |
| Screenshots (simulator) | [docs/screenshots/](docs/screenshots/) |
| Engineering report (Hebrew) | [docs/hebrew/ENGINEERING_REPORT_HE.md](docs/hebrew/ENGINEERING_REPORT_HE.md) |
| Hand-off, roadmap, known issues, changes | [HANDOFF.md](HANDOFF.md), [ROADMAP.md](ROADMAP.md), [KNOWN_ISSUES.md](KNOWN_ISSUES.md), [CHANGELOG.md](CHANGELOG.md) |
| Configuration example | [vgw/m17link_vgw/config/example.toml](vgw/m17link_vgw/config/example.toml) |

## Safety in one paragraph

**Physical transmission is off by default.** Two things must both be done before a Pluto or a DM32 transmits:

1. `radio.tx_enabled = true` in the configuration file.
2. An administrator arms TX in the web app. Arming lasts 10 minutes and is forgotten at restart.

**The DM32 has a third gate:** the operator confirms on the radio.

**Other rules:**

- Every transmission goes through one half-duplex scheduler, with airtime and hourly limits.
- After a restart nothing is sent automatically.
- Location sharing to Telegram is off by default.
- Nothing in this folder has been run on a real radio, SDR or Raspberry Pi yet: see the validation matrix.
