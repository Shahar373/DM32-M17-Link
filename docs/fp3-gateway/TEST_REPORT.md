<!-- SPDX-License-Identifier: MIT -->
# Test report

23 December 2026, one Linux x86-64 computer with 4 cores, Python 3.13, Node 22.
**Tested code: commit `699900170b754ffcd172631d36b9fa2b49f03082`** (`integration/fp3-gateway`). Later commits change only this folder's documents and pictures.
Labels: HOST, SIMULATION, SYNTHETIC. **No HARDWARE: nothing ran on a radio, an SDR or a Raspberry Pi, no RF was sent, and no real Telegram message.** The IMBE codec was replaced by a labelled
stand-in; its frames are random bits, not speech.

## Two complete runs, with the real shared library

| Tree | Tests |
|---|---|
| A. this branch | **3,689 passed, 0 failed**, 366 skipped |
| B. this branch merged with the firmware branch `integration/fp3-full-duplex-features` @ `0716e5f` (host contract revision 4), in a separate folder, not pushed | **3,677 passed, 0 failed**, 407 skipped |

Every pytest process printed where `m17link_vgw` and `m17link_hd` were imported from; all came from the tree under test. `tests/unit/test_hddata_pin.py` checks the same, and that the library is
the pinned one. The contract tests (`test_hd_host_contract.py`), which were skipped before, **ran and passed in both**. The merge had no conflicts.

| Suite | A | Skipped, and why |
|---|---|---|
| Gateway unit | 568 passed | – |
| Gateway integration, 41 files | 426 passed | 11: the firmware's own C code needs the RadioFoundry tree, which this session may not fetch. 1: covered by another test |
| Browser, desktop and phone, Hebrew and English | 51 passed, and the HD DATA and live-audio runs | – |
| `tests/gateway` | 105 passed | – |
| SDR: `sdr/tests`, `tests/sdr` | 424 + 165 passed | 5: Matplotlib, or the real gateway folder; they passed separately on `a7d1d22`. 1: Windows |
| HD DATA | 311 passed | 2: an IMBE library |
| SDK | 550 passed | 3: `python-bidi`; they passed separately on `a7d1d22` |
| Studio and host integration | 168 passed | 3: the reference Codec 2 build |
| System scenarios; Station Map; Home Station | 50; 175; 145 passed | – |
| Voice/data, storage, device diagnostics | 161; 40; 83 passed | 2: one obsolete, one optional codec build |
| Tools, memory, firmware validation | 155; 33; 27 passed | 9: RadioFoundry tree or memory builds |
| Firmware pages and profiles (`preview`, `home-e3`, `messenger-ui`) | 90; 2; 1 passed | 128: RadioFoundry tree |
| `tests/system_integration` | 10 passed | 199: a built firmware tree |
| `tests/fp3` (whole simulated radios with the image's C code) | – | **all**, in both trees: RadioFoundry tree. The firmware session runs them |
| Installer for a whole system (`test-dry-run.sh`) | passed | systemd itself |
| Frontend | type check and build pass | – |

CI on GitHub: `system-integration` failed on `d14b546` and was right: the idle status question had been made twice as frequent. The code was corrected in `6999001`
(8 s instead of 5 s; the test is unchanged). `windows-msvc` and `messenger-ui` are red here and fixed on the firmware branch (CI-01, CI-02 of the review).

## Stopping the radio (GW-13)

| What | Where | Result |
|---|---|---|
| The old behaviour: the gate closes, the packet in the radio is still sent, the radio stays armed | `test_what_the_gateway_did_before_the_gate_alone_stops_nothing` in `test_radio_stop.py` | shown |
| Queued M17 packets, Codec 2 streams, HD DATA bursts, HD LIVE calls, shutdown, reconnect, cancel, no answer, refused, lost cable, lapsed arming | `gateway/tests/integration/test_radio_stop.py`, 48 tests | passed |
| "Confirmed" on the page only when the radio confirmed it | browser test "radio: a stop is called confirmed only…" | passed |
| INT-01, INT-03, FW-09: who answers HD DATA; the packet's real end; everything sent follows a status request | the same file | passed |
| INT-02 (a call cut into pieces), FW-05 (a position not from GNSS) | `gateway/tests/unit/test_qa_int02_fw05.py`, 8 tests | passed |

The reviewer's own combined tests (`tests/combined` @ `dadb58a`, the Gateway on the real radio code) need RadioFoundry and **were not run in this session**. The firmware session ran them with
`005bcd9`, contract revision 4 and two lines that are in this branch since `af5a325`, and reported every case of GW-13, FW-09, INT-01, INT-02 and INT-03 as fixed. They should be repeated on the final commit.

## The independent review

Its Gateway and HD DATA tests (review commit `dadb58a`) were run on `6999001`: **84 passed, 0 failed**, 10 skipped (older branches that were not set up); 14 expected failures, all of them on FP2.1, the old base. Earlier, on `a7d1d22`: GW-01 to GW-10, GW-12, HD-02 and CT-02 are repaired. APL-01 has its own test in `tests/sdk`.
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

`make-release.sh` ran twice from `6999001`. The archives are identical. They contain no codec library and are not published.

## Again

```bash
cd gateway && python -m pytest -q tests/unit
cd gateway && python -m pytest -q tests/integration
SHARD=1/5 gateway/tests/browser/run.sh        # and 2/5 to 5/5
```
