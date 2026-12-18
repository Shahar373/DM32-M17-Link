# Vehicle gateway: known issues and limits

Status words are as in the [validation matrix](docs/hardware/HARDWARE_VALIDATION_MATRIX.md).

## Not verified (the largest open items)

| # | Issue | Consequence | Next step |
|---|---|---|---|
| K1 | No backend has run on real hardware: Pluto, split SDR and DM32 are HOST/SIMULATION/SYNTHETIC only | RF behaviour, frequency accuracy, timing and power are unknown | Operator steps PL-1…PL-6, SP-1…SP-4, DM-1…DM-4 |
| K2 | Nothing has run on a Raspberry Pi | Pi CPU, RAM, temperature, SD-card wear and boot behaviour are unknown. Endurance numbers are from an x86_64 development container | PI-1…PI-8 |
| K3 | Telegram has run only against the mock transport | Real API corner cases (e.g. message-thread chats, edits of old live locations) are untested | TG-2 with a test bot owned by the operator |
| K4 | Codec 2 interoperability with a DM32's own voice is not checked | A DM32 may play gateway voice differently (both use libcodec2 3200, so it is expected to work, but this is not claimed) | Hardware voice test |
| K5 | The operator's lab scripts `telegram_to_m17.py` / `telegram_rc1_once.py` are not in the repository | Their behaviour and compatibility are not known or assumed. On 2026-12-17 the operator reported that these lab paths work on real hardware (LAB-1…LAB-5); that proves the physical path, not the gateway | Commit them (without secrets) if they are to be compared |

## Functional limits (by design or pending firmware)

| # | Limit | Why |
|---|---|---|
| K6 | DM32 backend: text only. No voice, location or RSSI. | Needs firmware F2–F4 ([FIRMWARE_HANDOFF](docs/integration/FIRMWARE_HANDOFF.md)) |
| K7 | **An RC1 DM32 cannot transmit through the gateway.** Listen-before-talk now needs a known channel (G1): without firmware F1 (`channel_busy` / `rx_active`, only on `m17link-preview-next` with GW_META) the channel is `channel_unknown` and every message waits. With F1 the radio's own report is used. | Safety (SDR handoff G1). Not overridable by configuration. An attended override is a decision for the licence holder (not implemented) |
| K8 | TX arming is forgotten at every restart | Safety rule: an admin re-arms after a reboot |
| K9 | Location sharing switched on in Settings lasts until restart | Privacy rule: after a restart the configuration file decides (off by default). It is logged in Diagnostics. |
| K10 | Voice is never retried automatically, and nothing is re-sent after a restart without an operator | Safety rule |
| K11 | The bundled map is the low-resolution Natural Earth demo | For street detail, copy your own `.mbtiles` files into `<data_dir>/maps` (on the Pi: `/var/lib/m17link-gateway/vehicle/maps`) and restart. The Station Map's offline map files work. |
| K12 | WebSocket replay covers the last 2000 events held in memory | After a gateway restart, or a longer client outage, the web app reloads its state over REST |
| K13 | Text messages are limited to 821 UTF-8 bytes (`max_text_bytes` ≤ 821; default 800) | One M17 packet holds 823 bytes of data: type byte + text + NUL |
| K20 | Voice and normal text share one airtime budget (`max_airtime_s_per_hour`, 360 s); only urgent messages have a reserve | Under sustained voice load, normal text can wait on `budget_reserved` until it expires. Seen in the 2 h congestion run: 329.5 s of airtime in 28 transmissions, then text expired ([notes](docs/reports/ENDURANCE_HOST_2H_NOTES.md)). Possible change, not made: a separate voice share of the airtime budget |

| K21 | Autonomous sessions (G16) run on the simulator only | Physical unattended transmission is not authorized; a code constant refuses it ([AUTONOMOUS_OPERATION](docs/architecture/AUTONOMOUS_OPERATION.md)) |
| K22 | DM32: a forwarded call longer than 30 s has a gap at each 30 s boundary | The gateway never writes while the radio sends (PTT/data-line latch risk, PR #26), so the host session lapses; firmware session retention (R2) would remove the gap; F6 asks how a radio would announce it ([DM32_LINE_DISCIPLINE](docs/integration/DM32_LINE_DISCIPLINE.md)). No effect today: the DM32 backend takes no voice from the cable |
| K26 | DM32: three timing rules conflicted (SDK poll 0.25 s, adapter `STALE_S` 3 s, radio session 30 s / TX-rights lapse 30 s). With slow idle polling the adapter's 3 s test would have dropped `armed` between polls and during every call | Resolved in the gateway only (`radio/dm32/session.py`; the Phase 10 adapter is untouched): a status is current for arming for max(15 s, 1.5 x idle interval), no TX during a received call, TX rights lapse after 30 s of host silence or a radio restart and need a newer *armed* status (a new operator confirmation), and one keepalive follows a call inside the radio's 2 s window. SIMULATION only (fake clock, virtual radio, injected cable faults). The firmware's `SESSION_HOLD` (bit 11) is detected and a radio without it gets a visible warning (a call longer than 30 s loses its tail). Hardware H2b/H7/H8 not run |
| K27 | Reliable addressed messaging: only the application-side interface and delivery-state model exist (`core/delivery.py`, `messaging.reliable`, off by default) | No ACKREQ packet is sent, no receipt is read: the packet contract and the firmware's immediate ack (F7) are being settled with the firmware session. Broadcast and plain SMS are never retried. See [RELIABLE_MESSAGING_PROPOSAL](docs/integration/RELIABLE_MESSAGING_PROPOSAL.md) |
| K28 | The 12 h simulated endurance run has **not** completed | Two container runs were interrupted by container restarts at 5.0 h and 4 min; partial evidence is kept ([ENDURANCE_VEHICLE_12H](docs/reports/ENDURANCE_VEHICLE_12H.md)). The long campaign is to run on the physical Pi (SIMULATION on that host) |
| K24 | A false persistent busy channel on the operator's lab Pluto with the broad noise reference (median +5.40 dB, 100 % of frames above 3 dB at 200 kHz); a local reference and manual gain avoided it in a 3-cycle experiment. The AGC hypothesis is open | Owned by the SDR session (permanent DSP fix). The gateway does not copy the mask and does not weaken the unknown-channel inhibition ([SDR_DEPENDENCIES](docs/integration/SDR_DEPENDENCIES.md)). Until then the oldsdr profile uses manual gain |
| K25 | No acknowledgements, retries or receipts for text exist on the air path: the gateway sends plain SMS only | Proposal only ([RELIABLE_MESSAGING_PROPOSAL](docs/integration/RELIABLE_MESSAGING_PROPOSAL.md)); the DM32's own receipt leaves only with its next voice transmission (firmware request F7) |
| K23 | The default receiver is the baseline `Decoder` (no AFC). The modem receiver (AFC ±8 kHz) is opt-in with `[radio] receiver = "modem"` until SDR-PL-01…05 pass | Contract v1.1. A modem failure falls back to the Decoder and is reported in `health.modem.receiver_selection`. The RX/TX analog bandwidth stays 200 kHz until SDR-PL-04 |

## Code issues found in review: resolved in the stabilization round

| # | Issue | Resolution (HOST-tested) |
|---|---|---|
| K14 | `PlutoBackend.transmit` raised on an unsupported frame kind or oversized text, where the split-SDR backend returned a failed result | **Fixed.** Every refusal is a failed `TxResult` and nothing keys: TX disabled, unsupported kind, not ready, text too long, and a burst whose IQ would need more than `radio.pluto.max_tx_iq_mb` (default 256 MB). The IQ is now built in one preallocated buffer (peak for a 30 s voice burst at 1 MS/s: 392 MB RSS instead of about 500–620 MB, HOST). `tests/unit/test_backends.py` |
| K15 | The voice service did not enforce a state-transition table | **Fixed.** `core/voice.py` `TRANSITIONS`; an illegal change raises `bad_transition` and is logged. `tests/unit/test_queue_policy.py` |
| K16 | Starting and stopping the same `Gateway` object twice left its database closed | **Fixed.** `start()` reopens the database, refuses a second start while running; `stop()` is idempotent. `tests/integration/test_stabilization.py` |
| K17 | Two gateways (Phase 10 and vehicle) can be installed side by side, and the vehicle gateway did not take the device lock that the installer said it did (Phase 10 locks in `/var/lib/m17link-gateway/run`, the vehicle gateway in `/run/m17link`) | **Fixed for the radio; side-by-side install kept by design.** The vehicle gateway now takes the shared M17Link device lock for its Pluto / SDR / serial port in `/run/m17link` **and** in every existing directory of `radio.extra_lock_dirs` (default: the Phase 10 lock directory). If the device is busy the radio shows `unavailable: device in use: <holder>` and the gateway retries every 15 s; the web app stays up. Units, ports (8017 / 8480), config files and data directories stay separate. Convergence of the two gateways remains proposal [P5](docs/integration/INTEGRATION_PROPOSALS.md). `tests/unit/test_devlocks.py` |
| K18 | `m17link_sdr` has no packaging metadata | **Justified, and hardened.** The SDR package is outside this session's write scope ([P4](docs/integration/INTEGRATION_PROPOSALS.md)); the release vendors a copy and the release self-test imports it. New: the release carries `SHA256SUMS` for every file and `install.sh` refuses a release whose files changed after the build; `test-dry-run.sh` checks both. |
| K19 | Found during this round by CI on Python 3.11 (the Python of Raspberry Pi OS 12): `asyncio.wait_for` loses a cancellation when the awaited wake-up event is set in the same loop step (for example a `kick()` just before `stop()`). The service loop then never ended and `Gateway.stop()` waited forever; locally (Python 3.13) it never showed | **Fixed.** `m17link_vgw/aio.py` (`wait_event`, `wait_within`, `stop_task`, built on `asyncio.wait`) replaces every `wait_for` in the gateway; every service stop is bounded (10 s). Reproduced before the fix: 50 of 50 loops hung on 3.11, 0 after; 0 on 3.13 either way. `tests/unit/test_aio.py`; the CI pytest run now dumps stacks after 120 s (`faulthandler_timeout`). |

## Owned elsewhere (not touched by this session)

- The DM32 Hebrew notification asterisk bug: firmware session.
- Stale lines in `docs/protocol/KISS_INTERFACE.md`, `firmware/README.md` and `docs/architecture/RASPBERRY_PI_GATEWAY.md`
  ([P2, P3](docs/integration/INTEGRATION_PROPOSALS.md)).
