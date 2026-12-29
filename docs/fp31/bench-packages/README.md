<!-- SPDX-License-Identifier: MIT -->
# Two packages for the bench: HW-G2 and ST-02 by reading

S7, 2026-12-29, at the owner's request. For radio A, Windows 10 and 11, 64 bit. **Not approved for use on a radio. The demonstration and the preflight may be used, with everything unplugged.** Candidate 4 (`83e6afc9…`) is unchanged.

| | `M17Link-FP31-HWG2-Cable-Check.zip` | `M17Link-FP31-ST02-Read.zip` |
|---|---|---|
| Around, unchanged | `line_check.py` `5318795a…` | `st02_read.py` `3c21f6b3…`, `st02.py` `fd7b9eda…`, debug tool `c2bab677…` |
| `1_CHECK_PACKAGE.bat` | every file against the list | the same |
| `2`, `2b`, `2c…DEMO` | good cable, a cable that presses PTT, a stuck line | pass, a stray write, a restart that did not happen |
| `3_PREFLIGHT.bat` | this computer | this computer, the recovery file, the cable's report, the backups |
| `ONLY_AFTER_APPROVAL\` | the real check; the question after the PC's restart | the real check; the result so far |
| Guide, Hebrew | `START_HERE_HE.html`: every question of the window, what to do, what to type | the same |

Python is python.org's own signed build, unpacked, so the owner installs nothing. The scripts are readable, and the reviewed ones keep their reviewed digest.

## What stands before a port

1. **Demonstration and preflight load no serial library.** Names of cables come from the Windows registry.
2. The real run is one file per package, in its own folder. It refuses a package that is not whole, and anything but the typed sentence with **today's date**.
3. HW-G2: exactly one CH340, its name typed, gone again when unplugged. Only then the reviewed program starts, with its own four confirmations. Sending a byte is blocked. **The first unwanted flash ends the run**, and a FAIL is not repeated before a review. An earlier run that did not come to an end has to be explained first; the answer is kept beside its report.
4. ST-02: refuses without the right FP3 image, a full PASS of HW-G2 for radio A, with no FAIL or newer unfinished report beside it, and two equal reads of both memories, by the FP3 kit's own `read.json` two separate ones and begun after that PASS. They hold that image, and have radio A's calibration page. The same COM port as in HW-G2.
5. ST-02: only version, chip, memory read, the read's key and one ordinary restart can leave the computer. A memory write, a pin, a key press or any other command stops before the port. This is a second barrier; the firmware's own guard stays.
6. A demonstration's report carries the radio "DEMO" and lies in its own folder. No real step takes it.

## Who clears a FAIL

**Only the review, in writing, naming the report.** The package has no switch for it, on purpose. When the review allows another run, the package is unpacked anew into a new folder; the folder with the failed report stays as it is. All reports go to the review, unfinished ones too. A FAIL at "cable without power" ends the run before the ways of opening are tried: it says nothing about them.

No firmware is in the packages, and nothing in them can install one.

## What they cannot do

- **That the self-test ran is the operator's word** (S8-88). The program asks for the number of runs, the four rows and the times, and records them; it does not see the screen.
- **The approval is a sentence typed by the person at the computer.** It is no lock; the yes itself belongs in the project, in writing.
- That the dummy load is on, that TX inhibit is on, and that it is radio A in HW-G2 are the owner's words. In ST-02 the radio must run the expected image, but its serial number is only recorded, and compared by the review.
- Not known until tried: whether a CH340 under Windows sends the "break" of control 2 (then CANNOT JUDGE); how long a real ST-02 takes; Windows 11.
- Limits of the two programs themselves: [bench-drafts](../bench-drafts/README.md).

## Build and test

```bash
python docs/fp31/bench-packages/build_packages.py --python python-3.12.10-embed-amd64.zip --pyserial pyserial-3.5-py2.py3-none-any.whl --rf <RadioFoundry clone> --out out
```

```bash
M17_BENCH=<folder with both unpacked packages> python -m pytest -q docs/fp31/bench-packages/tests
```

All inputs are pinned by SHA-256, and the same input gives the same bytes on Linux and Windows. `workflow.yml` runs on `validation/composite-c4-windows-prep` only. Results: [RESULT.md](RESULT.md).
