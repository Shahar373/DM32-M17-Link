# Dependencies

## Firmware (pinned; never updated automatically)

| Item | Pin | Where |
|---|---|---|
| RadioFoundry main | `606f3fe` | `firmware/upstream.lock` |
| RadioFoundry PR 1593 (M17), the build base | `56417e3` | same |
| C-SKY GCC | 14.2.0, container image `rfoundry-csky-gcc14:20261011b`, layer SHA-256 in the lock file | same |
| Codec 2 | built from source for host tests (`tools/scripts/build_codec2.sh`); LGPL, relink kit for firmware (`firmware/scripts/make_relink_kit.sh`) | [CODEC2_LICENCE_PATHS.md](CODEC2_LICENCE_PATHS.md) |

Updating the RadioFoundry pin is its own PR, with the full build matrix, stack gate and memory comparison. Phase 16
did not change it.

## C core

C11, CMake ≥ 3.16; no third-party runtime dependencies. The conformance vectors are a pinned submodule
(`upstream/m17-conformance`).

## Python (3.11 on Raspberry Pi OS Bookworm; 3.12 tested in CI)

| Package | Range | Used by |
|---|---|---|
| fastapi | `>=0.110,<1` | gateway, Station Map, Home Station |
| uvicorn | `>=0.29,<1` | same |
| pydantic | `>=2.5,<3` | same |
| websockets | `>=12,<18` | same |
| pyserial | `>=3.5,<4` | gateway (radio serial link) |
| numpy | `>=1.24,<3` | SDR receiver, SDK DSP |
| PySide6 | latest | Studio only |
| SoapySDR bindings | system package, optional | SDR live sources (not in CI) |
| pytest, httpx | test only | all suites |
| jsonschema | test only | `tests/memory` |

Per-application lists: `gateway/requirements.txt`, `station_map/requirements.txt`, `home_station/requirements.txt`,
`sdr/requirements.txt`. The web front ends use no CDN and no npm packages at run time; vendored files (Leaflet in the
Station Map) are under `station_map/m17link_station_map/web/vendor/` with their licences in
[station_map/THIRD_PARTY_NOTICES.md](../../station_map/THIRD_PARTY_NOTICES.md) (Leaflet 1.9.4, BSD-2; markercluster 1.5.3, MIT). Node.js is used only by tests that check the JavaScript.

## CI actions

`actions/checkout@v4`, `actions/setup-python@v5`, `actions/upload-artifact@v4`. Permissions are `contents: read` at
the workflow level.
