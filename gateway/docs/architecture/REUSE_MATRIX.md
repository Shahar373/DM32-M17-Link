# Reuse matrix: M17Link vehicle gateway

The vehicle gateway (`gateway/vgw/m17link_vgw`) is new code built mostly from existing parts of this repository.
This page lists what it reuses, at which revision, how, and how each part was checked.

**Revision:** the last commit that changed each path on `origin/develop` at `2e0f68a`, the base of `feature/gateway`.

**Rules for reused code:**

- Nothing reused was edited. The gateway imports it read-only.
- A needed change to a shared part goes into
  [INTEGRATION_PROPOSALS.md](../integration/INTEGRATION_PROPOSALS.md), not into the shared code.

**Labels:**

- HOST: ran on the development container (x86_64, Python 3.13).
- SYNTHETIC: generated IQ or audio.
- SIMULATION: the gateway's simulator.
- Nothing here is HARDWARE or PI verified.

## Matrix

| Component | Path | Revision | Capabilities used | ARM64 | Reuse strategy | Adaptation | Licence | Validation |
|---|---|---|---|---|---|---|---|---|
| M17 core (C) | `core/`, `host/kiss/` | f91d7d2 | LSF/packet/stream baseband synthesis, 4FSK IQ (`m17_fm_iq`), receiver (`IqReceiver`), CRC, callsign encoding | Plain C11. Builds with cmake on aarch64; the repo's `apps-arm64` CI job builds it on an ARM64 runner. | Import through the SDK's ctypes binding; built on the Pi from source by `install.sh` | None. `make-release.sh` ships the sources with a 10-line top-level CMakeLists that builds only `m17link_core` | MIT | HOST/SYNTHETIC modem loopback: Hebrew SMS exact, 3200 voice 800/800 B, 1600 voice 400/400 B |
| Python SDK | `host/sdk/python/m17link` | 2372bd0 | `core` (ctypes), `kiss`, `bearer.encode_callsign`, `voice_msg.Codec`/`synthetic_speech`, `devlock` (via the Phase 10 serial transport) | Pure Python + numpy (aarch64 wheels exist) | pip-installed into the gateway venv | None | MIT | Its own suites (tests/sdk) plus every gateway test that loads it |
| Codec 2 | system `libcodec2` (or `tools/scripts/build_codec2.sh`) | upstream pinned c7d739e (CI) / distro 1.2 (dev) | Encode/decode 3200 and 1600 | Debian `libcodec2-1.0` exists for arm64 | Loaded at run time through `m17link.voice_msg` (dlopen). Never linked or shipped. | None | LGPL-2.1: loaded at run time only, not distributed | HOST: PCM → Codec 2 → PCM → OGG/Opus conversion tests |
| SDR decoder | `sdr/m17link_sdr` (`decoder`, `sources`) | 34cf802 | `Decoder` (IQ → M17 frames, raw stream events), `lsf_fields`, RX sources: SDRconnect, Soapy, file, synthetic | Pure Python + numpy. Soapy needs the system SoapySDR module. | Vendored into the release (`vendor/`; there is no packaging metadata) and put on the path by `_paths.py` | Wrapped by `radio/modem.py` `M17Demodulator`, which assembles voice streams from LSF + stream events and blanks RX during TX | MIT | HOST/SYNTHETIC: loopback through the real modem; split-SDR backend with the synthetic source |
| Station Map tiles | `station_map/m17link_station_map/mbtiles.py` + bundled `data/demo-natural-earth.mbtiles` | 988cb0a | `MapRegistry`: offline MBTiles, raster/vector, cache | Pure Python | pip-installed; the API calls `MapRegistry.tile()` | None | MIT; Natural Earth public domain | HOST: tile endpoint tests; browser map screen |
| Station Map location schema | `station_map/.../schema/location.v1` | 988cb0a | Field names and validity rules for positions | n/a | Same field meaning in the gateway API (`lat`, `lon`, `alt_m`, `speed_kmh`, `course_deg`, `fix_valid`) | The gateway adds `status` (valid/stale/lost/missing) and `age_s` | MIT | Unit tests of LocationService validation |
| Phase 10 gateway: DM32 KISS adapter | `gateway/m17link_gateway/radio.py` (`RadioAdapter`, `ExclusiveSerialTransport`) | 8014c8e | KISS + M17L control extension, capability parsing, TX arm request, operator approval, message state, device lock on the serial port | Pure Python + pyserial | pip-installed; wrapped by `radio/dm32` `Dm32SerialBackend` | `device_simulated` flag passed through to its own simulation check, which is kept as it is | MIT | SIMULATION: Phase 10 `SimWorld` + `PeerTransport`: refused before arm, transmitted after, ACK from 4X1ABC. Phase 10 suite: 99 passed (HOST) |
| Phase 10 gateway: simulated world | `gateway/m17link_gateway/simworld.py`, `m17link/peer_sim.py` | 8014c8e / 2372bd0 | A simulated DM32 peer speaking KISS | Pure Python | Test-only import | None | MIT | Used by the DM32 backend tests |
| Telegram Bot API client patterns | `sdr/m17link_sdr/telegram.py` (`BotApi`, `MockBotApi`) | 34cf802 | Patterns: long-poll offsets, token never in errors, mock API | n/a | **Not imported.** Re-implemented as `telegram/transport.py`, because the gateway needs sendVoice multipart, live location (send/edit/stop) and fault injection that the SDR notifier lacks | New `MockTransport` with the same no-network rule | MIT | HOST: mock transport tests, no network |
| Home Station | `home_station/` | 674a277 | Patterns only: token auth, redaction, backup, supervisor, system monitor | n/a | **Not imported.** It is a separate product with its own process model; importing it would couple two services' release cycles | Similar ideas re-implemented in `security/`, `services/system.py` | MIT | n/a |
| Leaflet | `station_map/.../web/vendor/leaflet` 1.9.4 | 988cb0a | Map rendering | n/a | Same library as an npm dependency of `gateway/frontend` | None | BSD-2-Clause | Browser tests |
| Firmware host interface | `firmware/host_interface/m17_tnc.h`, `m17link_port.h` | f91d7d2 | Reference only: opcode numbers, capability bits | n/a | Read for the [DM32 contract](../integration/DM32_GATEWAY_CONTRACT.md); not compiled or changed | None | MIT | Document review only |
| systemd units | `gateway/deploy/m17link-gateway.service` | 8014c8e | Pattern: Type=notify, watchdog, hardening | n/a | Pattern for `deployment/systemd/m17link-vgw.service` | A new unit name, so both can be installed side by side | MIT | `tests/tools/test_systemd_units.py` covers the new units too (8 passed) |

## Not reused, and why

| Candidate | Reason |
|---|---|
| Phase 10 gateway as the base application | Synchronous, single radio type (DM32 KISS), its own web UI and schema. The vehicle gateway needs four backends, a central half-duplex TX scheduler, voice and live location. Building on it would mean rewriting most of it inside a package the Phase 10 suite (99 tests) protects. Instead its radio adapter is imported, and convergence is proposed in [INTEGRATION_PROPOSALS.md](../integration/INTEGRATION_PROPOSALS.md). |
| `sdr` Telegram notifier | See the Telegram row above. |
| PR 22 lab scripts `telegram_to_m17.py`, `telegram_rc1_once.py` | They are in the operator's lab folder, not in the repository. Their contents were not seen and are not assumed. |
| pyadi-iio Pluto code | None existed in the repository. `radio/pluto` is new, written against the public pyadi-iio API. It has not been run against a Pluto (BLOCKED: no hardware access in this session). |

## Licences

- The gateway and all reused code are MIT.
- Codec 2 (LGPL-2.1) is loaded at run time only. It is neither shipped in the release nor linked.
- No proprietary codec material, firmware image or radio backup is included. `make-release.sh` refuses
  `*.bin`, `*.rdt`, `*.sqlite3` and token files, and anything shaped like a Telegram bot token.
