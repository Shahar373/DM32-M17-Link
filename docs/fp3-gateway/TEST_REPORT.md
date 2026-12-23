<!-- SPDX-License-Identifier: MIT -->
# Test report

23 December 2026, one Linux x86-64 computer with 4 cores, Python 3.13, Node 22.
**Tested code: commit `a7d1d228051c643bf40707d775c21900502c6324`** (`integration/fp3-gateway`). Later commits change only this folder's documents and pictures.
Labels: HOST, SIMULATION, SYNTHETIC. **No HARDWARE: nothing ran on a radio, an SDR or a Raspberry Pi, no RF was sent, and no real Telegram message.** The IMBE codec was replaced by a labelled
stand-in; its frames are random bits, not speech.

## Two complete runs, with the real shared library

| Tree | Tests |
|---|---|
| A. this branch | **3,628 passed, 0 failed**, 366 skipped |
| B. this branch merged with the firmware branch `integration/fp3-full-duplex-features` @ `ceab1bd`, in a separate folder, not pushed | **3,647 passed, 0 failed**, 369 skipped |

Every pytest process printed where `m17link_vgw` and `m17link_hd` were imported from; all came from the tree under test. `tests/unit/test_hddata_pin.py` checks the same, and that the library is
the pinned one. The contract tests (`test_hd_host_contract.py`), which were skipped before, **ran and passed in both**. The merge had no conflicts.

| Suite | A | Skipped, and why |
|---|---|---|
| Gateway unit | 560 passed | – |
| Gateway integration, 40 files | 376 passed | 11: the firmware's own C code needs the RadioFoundry tree, which this session may not fetch. 1: covered by another test |
| Browser, desktop and phone, Hebrew and English | 50 passed, and the HD DATA and live-audio runs | – |
| `tests/gateway` | 105 passed | – |
| SDR: `sdr/tests`, `tests/sdr` | 424 + 165 passed | 5 were run separately and passed (Matplotlib; the real gateway folder). 1: Windows |
| HD DATA | 308 passed | 2: an IMBE library |
| SDK | 550 passed | 3 were run separately with `python-bidi` and passed |
| Studio and host integration | 168 passed | 3: the reference Codec 2 build |
| System scenarios; Station Map; Home Station | 50; 175; 145 passed | – |
| Voice/data, storage, device diagnostics | 161; 40; 83 passed | 2: one obsolete, one optional codec build |
| Tools, memory, firmware validation | 155; 33; 27 passed | 9: RadioFoundry tree or memory builds |
| Firmware pages and profiles (`preview`, `home-e3`, `messenger-ui`) | 90; 2; 1 passed | 128: RadioFoundry tree |
| `tests/system_integration` | 10 passed | 199: a built firmware tree |
| `tests/fp3` (whole simulated radios with the image's C code) | – | **all**, in both trees: RadioFoundry tree. The firmware session runs them |
| Installer for a whole system (`test-dry-run.sh`) | passed | systemd itself |
| Frontend | type check and build pass | – |

GitHub's `gateway-ci` and `hddata` passed on `a7d1d22`.

## The independent review

Its own tests were run on `a7d1d22`. A repaired finding shows there as an unexpected pass: GW-01 to GW-10, GW-12, HD-02 and CT-02 are repaired. APL-01 has its own test in `tests/sdk`.
Three tests needed a change in a copy, and the original files are untouched:

| Test | Why |
|---|---|
| CT-02 | its simulated radio is older than STATUS_GET. The gateway now refuses to send through such a radio, so the copy answers STATUS_GET |
| HD-02 | it expects "cancelled"; the shared library now holds the object for the operator. Nothing is sent in either case |
| GW-12 | it sets `M17GW_HOME`, which `m17gw` had only in one commit. The tool now refuses to run when that variable is set, instead of ignoring it |

`test_a_configuration_with_hddata_does_not_stop_the_fp21_gateway` still fails, as it must: it tests FP2.1 itself. `m17gw` and `rollback.sh` now notice this case before they stop anything.

## Not run

- systemd, ARM64, Debian 13, SoapySDR, a real CH340, the real IMBE codec.
- `tests/audio-lab`, the conformance submodule, the long endurance runs, an installation without Internet (`--wheels`).

## Found and corrected while testing

| What | Correction |
|---|---|
| A text to everybody was shown as sent privately to the gateway (DM32) | the destination is taken from the packet |
| The page "not reachable" stopped trying after one attempt | it goes on |
| One page asked the same question up to three times, close to the request limit | identical requests of one moment are shared. The limit is unchanged |
| Before arming, a DM32 was said to transmit on the configured frequency | it says that the channel selected on the radio counts |
| `hddata.mjs` could not pass where only one of the two codecs is installed | it counts what it sent |
| One new scenario read a state too early | it waits for the final state |
| Rolling back to a program that does not know a new section of the configuration stopped the running gateway first | asked before anything stops; `rollback --config` |
| A blocked HD DATA transfer was shown as "sending" | shown as waiting, with the reason |
| With the simulator at full speed, a blocked object was held at once (30 minutes of simulated time) | the library's owner changed it to the operator's clock |

No test was removed, weakened or skipped to get these results.

## The fifteen scenarios

The table from scenario to test is in `gateway/tests/integration/test_fp3_scenarios.py` (`SCENARIOS`), and a test checks that each named test exists. All passed.

## Reproducible release

`make-release.sh` ran twice from `a7d1d22`. The archives are identical: `b34164f9fd540fe32aac0ff950f2d01909901e8fb522aaa0c62aa9f6da1fe731`. They contain no codec library and are not published.

## Again

```bash
cd gateway && python -m pytest -q tests/unit
cd gateway && python -m pytest -q tests/integration
SHARD=1/5 gateway/tests/browser/run.sh        # and 2/5 to 5/5
```
