<!-- SPDX-License-Identifier: MIT -->
# Hand-off: FP3 installation and acceptance kit

23 December 2026. Branch `release/fp3-rc1-preparation`, from `integration/field-preview-2.1` @ `7261563`. **No approved firmware, no installation approval. Every candidate is PENDING.** This session used no radio, port or SDR.

| | |
|---|---|
| **Usable now** | the radio backup kit: `make_backup_kit.py` and [BACKUP_RADIO_B_HE.md](BACKUP_RADIO_B_HE.md). It reads, backs up and identifies radio B without any FP3 firmware (SIMULATION, with both known kinds of radio B). The FP3 kit accepts its result later |
| Done (HOST, SIMULATION, SYNTHETIC) | identification, two reads, prepare, rehearse, connected preflight, install, read-back, return to stock, to FP2 and between the two FP3 kinds, for `rx-only` and `bidirectional`; packer; common release manifest; workbooks; Hebrew instructions |
| Tried privately (BUILD, SIMULATION) | both kinds at `0ba6560`: `m17link-fp3-full` (764,148 B) and `m17link-fp3-hd-lab` (737,248 B), each built twice with one result; the first has the hash that the firmware session published. Packed as UNVERIFIED past the record and the pins, and taken through the simulated procedure: bidirectional on A and B, rx-only to bidirectional and back on B. The kits were deleted. Nothing is recorded in `candidate.json` |
| Not done | anything with a real radio or the real DM32-Trunking front end (private; the simulation uses a stand-in, the owner's own `rehearse` uses the real one) |
| Files | only `tools/fp3-kit/`, `docs/fp3-kit/`, `tests/fp3_kit/`, `.github/workflows/fp3-kit-ci.yml` |
| Contracts changed | none. `tools/fp2`, `tools/fp21` and their documents, and the workbook with 98 tests, are unchanged and compared by hash |

## The two radios

HARDWARE, read only, reported by the owner on 2026-12-23. Contents and hashes stay with the owner.

| | Radio A | Radio B |
|---|---|---|
| Stock firmware, codec | `DM32.NRF.01.049`, `dm32-nrf-049` | the same |
| Holds now | FP2 | the factory firmware |
| Program flash | `c84014`, 1 MiB | the same |
| Data flash | `852018` Puya, 16 MiB | `ef4018` Winbond, 16 MiB |
| Calibration page | `0x0B3000` | `0x0A7000`, other contents |
| Backup | two old reads | two equal reads, no retries; `BACKUP PASS`, `IDENTIFIED` |

### Evidence from the owner's computer (2026-12-23)

Reported by the owner; this session saw neither the dumps nor the output. None of it is a start of M17Link firmware on a radio.

| What | Result |
|---|---|
| Backup kit of `a772f42`, Windows PowerShell 5.1, Python 3.12.10 | `KIT PASS`, `PREREQUISITES PASS` for radio A and for radio B. The `KeyError: 'merged'` is gone |
| `review/fp3/tools/q128_startup_check.py` (`76a0ba6`) on the original backup of each radio, the same result for both | settings ring and journal usable (0 records, 0 items that are neither blank nor ours); codeplug not judged foreign (0 good, 0 bad, 18 sectors read, none with data); preferences at `0x70E000` empty; prediction: a first start saves settings, channels and preferences |
| Build computer | WSL 2, Ubuntu 24.04, C-SKY GCC 14.2.0, both pinned RadioFoundry revisions fetched |

- **K18 is clear for both original backup images.** No storage claim or erase is needed or asked for.
- **Not verified on hardware:** that anything is kept after a restart. Radio A runs FP2 now; its backup is older than that, so its data flash today may differ.
- The kit's own `storage` command (`3f973c6`) was not run by the owner. On 98 synthetic images it and the review's tool agree (HOST).

- **Firmware:** no address is built in. RadioFoundry's driver looks for the page in `0x1000`–`0xC8FFF`; `test_calibration_driver.py` compiles it at both pinned revisions and finds `0x0B3000`, `0x0A7000` and `0x0B1000` (HOST). Its flash driver refuses every write below `0x700000`. `EF4018` is one of the four chips that its board file names for the DM-32UV; whether FP3 runs with it, only the first start shows.
- **Kit:** every step takes the address from the radio's own backup. The simulated radio B now has radio B's chip and address. M17Link's own preflight, which knew only `0x0B3000`, was left out for such a radio; it now runs for both.
- **The read that seemed to hang:** the tool's text stayed in Python's buffer. The kit now starts every Python with `-u`, and a test holds the tool until its first line was seen.

## What the kit waits for

| # | Missing | Who |
|---|---|---|
| 1 | The official candidate commit on `integration/field-preview-3`. The branch exists; its regression and CI are not finished | integration |
| 2 | The review of the final commit. FW-01, FW-02, FW-09 and INT-03 are closed according to the review at `0ba6560` (`review/fp3-release-readiness` @ `d9ecdff`) | review |
| 3 | HD LIVE over USB: SIMULATION only. The DM32's data line is also its PTT line, and both directions at once were never tried on one: procedure U begins on a dummy load for that reason | the operator |
| 4 | The final Gateway commit. GW-13 is closed according to the same review, at `6999001`; the branch after it changes documents only | gateway session |
| 5 | Final regression results, then the owner's approval of each kind | firmware session, owner |
| 6 | The new shared preflight and `tools/fp3/clean_build.sh` (`f87f9d1`) on the integration branch: `build_candidate.sh` needs them | integration |
| 7 | IMBE licence decision; permission and emission decision for HD transmission; the rule for HD receipts | owner |
| 8 | `PREREQUISITES PASS` for both radios (`FP3.bat prereq`, also in the backup kit; both reported as passed, above). A second copy of a backup is optional: nothing in the kit requires it | owner |
| 9 | A signal generator for the cabled HD reception tests | owner |
| 10 | ST-02: permission to write a pattern into the modem's RAM through the debug link, step 1.5 of `docs/fp3/TWO_RADIO_PLAN.md`. The workbook asks for it in procedure R, before any setting is changed | owner |

The findings are from `review/fp3-release-readiness` @ `d9ecdff`. The workbook follows revision 4 of the host contract; a new revision needs a look at its rows, above all procedures F, R and U.
The review also looked at this kit (`review/fp3/reports/kit.md` there, at `1adae42`: sound). Its three findings are repaired: KIT-01, GW-13, FW-09 and INT-03 are now required by the release manifest; KIT-02, the files that `stubtool.py` loads are compared too, in both RadioFoundry copies; KIT-03, the merged image's name holds the commit, so a repaired build can follow. KIT-04 (at `d9ecdff`) is repaired as well: a text that met a busy channel is expected once after the channel clears.
The firmware session's own plan (`docs/fp3/TWO_RADIO_PLAN.md` there) has separate approvals T-A to T-E; the workbook has two, stage 3 and HD. Where they differ, the stricter one holds.

Next step when 1 to 4 exist: [PACKAGING.md](PACKAGING.md), "Steps".
