# Vehicle gateway: known issues and limits

Status words are as in the [validation matrix](docs/hardware/HARDWARE_VALIDATION_MATRIX.md).

## Not verified (the largest open items)

| # | Issue | Consequence | Next step |
|---|---|---|---|
| K1 | No backend has run on real hardware: Pluto, split SDR and DM32 are HOST/SIMULATION/SYNTHETIC only | RF behaviour, frequency accuracy, timing and power are unknown | Operator steps PL-1…PL-6, SP-1…SP-4, DM-1…DM-4 |
| K2 | Nothing has run on a Raspberry Pi | Pi CPU, RAM, temperature, SD-card wear and boot behaviour are unknown. Endurance numbers are from an x86_64 development container | PI-1…PI-8 |
| K3 | Telegram has run only against the mock transport | Real API corner cases (e.g. message-thread chats, edits of old live locations) are untested | TG-2 with a test bot owned by the operator |
| K4 | Codec 2 interoperability with a DM32's own voice is not checked | A DM32 may play gateway voice differently (both use libcodec2 3200, so it is expected to work, but this is not claimed) | Hardware voice test |
| K5 | The operator's lab scripts `telegram_to_m17.py` / `telegram_rc1_once.py` are not in the repository | Their behaviour and compatibility are not known or assumed | Commit them (without secrets) if they are to be compared |

## Functional limits (by design or pending firmware)

| # | Limit | Why |
|---|---|---|
| K6 | DM32 backend: text only. No voice, location, channel busy or RSSI. | Needs firmware F1–F4 ([FIRMWARE_HANDOFF](docs/integration/FIRMWARE_HANDOFF.md)) |
| K7 | DM32 listen-before-talk is a fixed 1 s gap | No channel-busy over KISS yet (F1) |
| K8 | TX arming is forgotten at every restart | Safety rule: an admin re-arms after a reboot |
| K9 | Location sharing switched on in Settings lasts until restart | Privacy rule: after a restart the configuration file decides (off by default). It is logged in Diagnostics. |
| K10 | Voice is never retried automatically, and nothing is re-sent after a restart without an operator | Safety rule |
| K11 | The bundled map is the low-resolution Natural Earth demo | For street detail, copy your own `.mbtiles` files into `<data_dir>/maps` (on the Pi: `/var/lib/m17link-gateway/vehicle/maps`) and restart. The Station Map's offline map files work. |
| K12 | WebSocket replay covers the last 2000 events held in memory | After a gateway restart, or a longer client outage, the web app reloads its state over REST |
| K13 | Text messages are limited to 821 UTF-8 bytes (`max_text_bytes` ≤ 821; default 800) | One M17 packet holds 823 bytes of data: type byte + text + NUL |

## Code issues found in review, not yet changed

| # | Issue | Impact |
|---|---|---|
| K14 | `PlutoBackend.transmit` raises on an unsupported frame kind or oversized text, where the split-SDR backend returns a failed result | None in practice: the scheduler turns both into a failed result. Inconsistent API. |
| K15 | The voice service does not enforce a state-transition table the way text messages do | A programming error could make an illegal voice state change. No such path is known. |
| K16 | Starting and stopping the same `Gateway` object twice (e.g. two test-client lifespans) leaves its database closed | Production starts once per process. The tests avoid it. |
| K17 | Two gateways (Phase 10 and vehicle) can be installed side by side | They share `/opt`, `/etc` and `/var/lib/m17link-gateway` parent directories, with separate units, config files, data sub-directories and ports. Convergence: [P5](docs/integration/INTEGRATION_PROPOSALS.md) |
| K18 | `m17link_sdr` has no packaging metadata | The release vendors a copy ([P4](docs/integration/INTEGRATION_PROPOSALS.md)) |

## Owned elsewhere (not touched by this session)

- The DM32 Hebrew notification asterisk bug: firmware session.
- Stale lines in `docs/protocol/KISS_INTERFACE.md`, `firmware/README.md` and `docs/architecture/RASPBERRY_PI_GATEWAY.md`
  ([P2, P3](docs/integration/INTEGRATION_PROPOSALS.md)).
