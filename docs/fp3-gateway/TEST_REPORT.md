<!-- SPDX-License-Identifier: MIT -->
# Test report

23 December 2026, one Linux x86-64 computer with 4 cores, Python 3.13, Node 22. Tested code: commit `3cf2a6f51d448d260264bdd9b068c4e65aa06cf5`; later commits: see "With the firmware branch's newer `hddata/`".
Labels: HOST, SIMULATION, SYNTHETIC. **No HARDWARE: nothing ran on a radio, an SDR or a Raspberry Pi, and no real Telegram message was sent.**

## Results

| Suite | Result | Skipped, and why |
|---|---|---|
| Gateway unit tests | 554 passed | – |
| Gateway integration, 37 files | 329 passed | 12: the firmware's own C code needs the RadioFoundry tree, which this session may not fetch |
| Browser: desktop and phone, Hebrew and English | 50 passed, and the HD DATA and live-audio runs | IMBE parts: no codec here |
| `tests/gateway` | 105 passed | – |
| SDR: `sdr/tests`, `tests/sdr` | 424 + 165 passed | 5 + 1: optional programs or captures |
| HD DATA | 298 passed | 2: codec |
| SDK | 541 passed | 4 |
| Studio and host integration (`tests/integration`) | 168 passed | 3: the reference Codec 2 build |
| System scenarios | 50 passed | – |
| Station Map, Home Station | 175 + 145 passed | – |
| Voice/data, storage, device diagnostics, memory, tools | 161 + 40 + 83 + 33 passed, tools 155 | 2 + 0 + 0 + 7 + 1 |
| Firmware profiles (`tests/preview`) | 89 passed | 101: RadioFoundry tree |
| `tests/system_integration`, `tests/fp3` | 10 passed, none | 199 + 2: a built firmware tree |
| Installer for a whole system (`test-dry-run.sh`) | passed | systemd itself |
| Frontend | type check and build pass | – |

`tests/integration/test_api_hddata_trx.py` and the like run a simulated firmware that can transmit. The real one is on another branch and has not run on a radio.

## With the firmware branch's newer `hddata/`

After the runs above, the HD DATA tests were repeated with `hddata/` from `integration/fp3-full-duplex-features` (`705eac8`, host contract revision 2) in a separate folder, and the
changed parts again here. Newer library: 11 + 14 + 48 passed, and 2 new ones for the contract. This checkout: 11 + 14 + 30 + 6 passed, the 2 new ones skipped. The complete suites were not
repeated after this change (`radio/dm32/hdtrx.py`, `core/hddata.py`). One test now lets the simulated partner run for 4 seconds first: with the newer library a burst that the
operator stopped is asked about, not repeated, and a partner that has just started cannot prove that it never had the message.

## Not run

- systemd, ARM64, Debian 13, SoapySDR, a real CH340.
- GitHub's CI for this branch, the conformance submodule, `tests/audio-lab`, and the long endurance runs.
- An installation without Internet (`--wheels`).

## Found and corrected while testing

| What | Correction |
|---|---|
| A text to everybody was shown as sent privately to the gateway (DM32) | the destination is taken from the packet |
| The page "not reachable" stopped trying after one attempt | it goes on |
| One page asked the same question up to three times, close to the request limit | identical requests of one moment are shared. The limit is unchanged |
| Before arming, a DM32 was said to transmit on the configured frequency | it says that the channel selected on the radio counts |
| `hddata.mjs` could not pass where only one of the two codecs is installed | it counts what it sent |
| One new scenario read a state too early | it waits for the final state |

No test was removed, weakened or skipped to get these results.

## The fifteen scenarios

The table from scenario to test is in `gateway/tests/integration/test_fp3_scenarios.py` (`SCENARIOS`), and a test checks that each named test exists. All passed. Scenario 4 uses a labelled
stand-in for the IMBE codec. In scenario 10 the DM32 is simulated and the RSP1B hears synthetic IQ.

## Reproducible release

`make-release.sh` ran twice from the same commit, in two folders with separate web builds.
The archives are identical: `0f4b9f65b6192b1735ff57cd85b89696132311d841ac3c89f15ecac9fb8e7021`.
The archive is not published.

## Again

```bash
cd gateway && python -m pytest -q tests/unit
cd gateway && python -m pytest -q tests/integration
SHARD=1/4 gateway/tests/browser/run.sh        # and 2/4, 3/4, 4/4
```
