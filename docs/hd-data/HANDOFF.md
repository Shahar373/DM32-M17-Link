<!-- SPDX-License-Identifier: MIT -->
# Hand-off: HD DATA prototype

> State of the prototype branch. What FP3 added since is in the [README](README.md) and the [roadmap](INTEGRATION_ROADMAP.md): web page, turn-taking, receive-only session.

- **Branch:** `feature/hd-data-prototype`, from the research commit `95c59d7`. No PR; merging is the owner's decision.

## Done

| What | Evidence |
|---|---|
| Wire coding, selective repeat, objects, durable store, station (`hddata/m17link_hd`) | HOST; symbols equal to the research reference |
| Whole transfers over lossy and interrupted links, program restarts, random fault tests | SIMULATION |
| Transfers through real 4FSK samples and the receiver model | SYNTHETIC |
| Voice messages, IMBE and Opus | HOST, SYNTHETIC audio; nobody listened |
| Raw-frame interface with a simulated radio | SIMULATION |
| Gateway API and Studio tab | SIMULATION |
| Comparison with M17 packets and APL | SIMULATION |
| Handheld text and position in C | HOST; size measured with the DM32's compiler |

## Tests run before the push, all on a computer

| Suite | Result |
|---|---|
| `tests/hddata` | 268 passed; in a clean environment built like CI: 267 passed, 1 skipped (IMBE library) |
| `tests/integration/*studio*` (with the new tab) | 43 passed, 1 skipped |
| `gateway/tests` (with the new API) | 816 passed, 12 skipped |
| `tests/sdk` (split into parallel runs) | 540 passed, 5 skipped |
| `tests/tools`; HD research tests | 154 passed, 1 skipped; 59 passed |
| Links, file-name collisions, binaries | clean |

Not run: SDR, Station Map, Home Station, datavoice, `tests/system`, firmware builds, and the integration tests outside Studio. This branch changes nothing they use.

## Not done

- No web page in the Gateway, and no turn-taking with its M17 queue (roadmap S2, S3).
- No firmware. Nothing was flashed, received or transmitted. The raw interface is a proposal. (Since then the [FP3 laboratory](../fp3/HD_LAB.md) has a receive-only firmware part and this interface.)
- Handheld voice storage: [no-go](HANDHELD_VOICE_STORAGE.md), not implemented.
- Not measured: DM32 processing time, real turnaround, fast fading, Raspberry Pi load, listening quality.
- The new CI file has not run yet when this was written. IMBE tests are skipped there, because its library is not fetched.

## Known limits

- A receiver that was just switched on cannot prove that it never had an object, so losing the whole first burst can end UNKNOWN. *Send again* solves it without showing a duplicate.
- About one damaged frame in 65,536 passes its CRC-16. The object check then refuses the transfer and it must be sent again.
- No encryption and no authentication. A callsign can be faked.
- An older Gateway refuses a configuration file that contains `[hddata]`.

## Safety

The FP2 image, its profiles and `firmware/upstream.lock` are unchanged. The DATA ONLY receiver is enabled nowhere new. `tests/hddata/test_boundaries.py` checks both and the transmit lock.

## Shared contracts and hot files

- No existing format changed. Position and telemetry bodies are reused. KISS port 3 and capability bit 16 are **proposals** that need agreement.
- Hot file touched: `STATUS.md`, one table row.
- Other existing files touched: `docs/INDEX.md`; Gateway `_paths.py`, `api`, `config`, `core/gateway.py`, `events`, `API.md`, `CHANGELOG.md`; Studio `app.py`.

## Next step

Roadmap [S1 to S3](INTEGRATION_ROADMAP.md): review, web page, Gateway scheduler. The first radio step, H1, only receives and needs the operator.
