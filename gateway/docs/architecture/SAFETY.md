# Safety, security and privacy rules of the vehicle gateway

Each rule says where it is enforced and which test covers it. The tests are under `gateway/tests`. "HOST" means
the test ran on a development machine, never on the Pi or on hardware.

## RF transmission

| Rule | Enforced in | Test |
|---|---|---|
| Physical TX is off by default (`radio.tx_enabled = false`) | `config` default; `example.toml` | `test_config.py`, `deployment/test-dry-run.sh` (installed configuration) |
| TX also needs an admin to arm it at run time. Arming expires (600 s) and is never persisted. | `radio/txgate.py` | `test_txgate.py` |
| One transmission at a time (half duplex); no overlapping TX | `radio/scheduler.py`, single worker | `test_scheduler.py` |
| The gate is checked at key-up, not at queue time | `RadioScheduler._run` | `test_scheduler.py` |
| Bounded airtime per transmission (10.5 s; voice 31 s) and per hour (120) | scheduler + gate | `test_scheduler.py`, `test_txgate.py` |
| No retry in the scheduler; text retries bounded (3) and expiring (1 h); voice never retried automatically | `core/messages.py`, `core/voice.py` | `test_messages.py`, `test_voice.py` |
| Duplicate submissions refused | scheduler (ref) + message idempotency keys | `test_scheduler.py`, `test_messages.py` |
| Nothing is sent automatically after a restart: queued items are held, in-flight items become DELIVERY_UNKNOWN | `recover()` in messages, voice, Telegram outbox | `test_messages.py`, `test_voice.py`, `test_telegram_service.py` |
| A simulator can never become a physical transmitter by accident: the backend is chosen only from the configuration file; `/api/v1/sim` works only with the simulator; a device that says it is simulated is refused unless configured | `core/gateway.make_backend`, API, Phase 10 check | `test_backends.py`, `test_api_sim.py` |
| Pluto TX refused when `tx_enabled` is false even if called directly; TX attenuated to −89.75 dB and LO off between bursts | `radio/pluto` | `test_backends.py` (fake device) |
| DM32: the operator must confirm host TX on the radio; the gateway opens the port with DTR/RTS inactive and never raises them (the cable shares the PTT line). Linux may raise them for an instant while it opens a port; whether that keys a radio is not known (HW-G2) | firmware + Phase 10 serial transport | simulation only |
| Frequency, power and mode are never changed over the DM32 link | not implemented by design | — |
| The Pluto +3600 Hz correction seen on one lab unit is **not** a default (all corrections 0) | `config` | `test_config.py` |

## Telegram

| Rule | Where |
|---|---|
| The bot token lives in a file (mode 600). It is never in the configuration, a log, an API answer, an export or an exception message. | `telegram/transport.read_token`, `security.redact`, `config.public_dict` |
| Only listed users (`allowed_users`, `admin_users`) are answered and may send to the radio; only admins may arm or disarm TX (`/arm`, `/disarm`) | `telegram/service.py` |
| Per-user rate limit (10/min) | same |
| No loops: Telegram-originated messages are never forwarded back to Telegram | `forward_message` (origin check) |
| No delivery claims: "sent by radio" is not "delivered"; only an ACK is | `report_outcome` |
| CI and the simulator never touch the network (`MockTransport`) | `telegram/transport.py` |

## Location privacy

- **Off by default.** `location.sharing_enabled = false`, so no position goes to Telegram.
  - The demo configuration turns it on: simulated stations only.
- **Turning it on at run time.** The Settings page switches it on for the running process only. A restart goes
  back to the configuration file's value. To keep it on, change the file.
- **What is never shown as a position:**
  - an invalid fix;
  - 0,0;
  - a fix too far in the future or too old.
- **Missing and stale fixes.** "Missing" and "stale" are shown as such. The last good position is never
  presented as current.

## Web and API security

- **Authentication.** The server listens on 127.0.0.1 by default; use the Tailscale address for remote access.
  Auth is required unless loopback-only.
- **Tokens.** Stored as SHA-256 hashes only, in a mode-600 file.
- **Cookies.** Sessions are HttpOnly and SameSite=Strict, with a CSRF header for changes.
- **Limits.** Login and API rate limits; a request body limit (2.5 MB); an upload size limit (2 MB) and a
  duration limit (30 s). Uploads are decoded by ffmpeg into raw PCM with a duration cap.
- **Headers.** CSP (nothing outside the gateway, except images of the map providers in `[maps]`, none by default), `X-Content-Type-Options`, `Referrer-Policy` and frame denial.
- **Diagnostics export.** It contains no tokens, no token paths and no Telegram chat secrets. It is redacted
  twice.
- **Bounded queues everywhere:**

  | Queue | Limit |
  |---|---|
  | Outgoing messages | 200 |
  | Voice messages | 20 |
  | Telegram outbox | 500 |
  | Scheduler | bounded |
  | WebSocket, per client | 1000 (drop-oldest) |
  | Event ring | 2000 |

## Host and coexistence

- **Network.** The installer never changes network settings (no firewall, no Wi-Fi, no Tailscale changes).
  `inspect.sh` only reads.
- **Other services.** It never stops, disables or reconfigures other SDR or radio services. The SDR backends
  assume shared hardware and use the M17Link device lock.
- **User data.** It never deletes user data without asking. `uninstall.sh` keeps data unless `--purge` is
  confirmed, and makes a final backup first.
- **Phase 10 gateway.** The vehicle gateway does not touch its data (`gateway.sqlite3` at the top of
  `/var/lib/m17link-gateway`). The vehicle gateway's data is in the `vehicle/` sub-directory.

## What is NOT verified

None of the RF, Pluto, split-SDR or DM32 paths has run on real hardware in this session. All RF results are
SYNTHETIC (IQ generated and decoded in software) or SIMULATION. See
[HARDWARE_VALIDATION_MATRIX.md](../hardware/HARDWARE_VALIDATION_MATRIX.md).
