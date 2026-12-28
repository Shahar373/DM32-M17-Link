<!-- SPDX-License-Identifier: MIT -->
# The laboratory as one ZIP

[`LRD-LAB.zip`](LRD-LAB.zip) is phase 2's analysis laboratory, on its own: nothing else of this repository is needed. Unpack it, open `START_HERE_HE.html` (Hebrew), double-click `START_LAB.bat`. It reads recordings. It never opens a radio or an SDR and sends nothing.

| In it | |
|---|---|
| `START_LAB.bat` | sets up Python packages once, checks itself, opens the page. Also: `demo`, `check`, `analyse`, `sdr` |
| `CHECK_RECORDING.bat` | drop a capture folder or an IQ file on it: is it usable, and what is in it? |
| `START_HERE_HE.html` | quick start, how to import an SDR recording, limits |
| `example-report-SYNTHETIC.html` | a finished report. Works without installing anything |
| `start_lab.sh` | the same for Linux |

It needs 64-bit Python 3.11 or newer and, the first time, the internet for numpy and scipy. Without the internet: put the wheels in a folder `wheels` beside it.

## Tried, and not tried

| | Result |
|---|---|
| Linux, fresh folder, `demo`, `check`, both kinds of recording | works (`tests/test_package.py`) |
| **Wine 9 on Linux** with Python 3.12 for Windows: no Python there, first start, folder with a space, broken environment, demo, check, capture, damaged capture, IQ WAV, wrong file, the page | works |
| **Windows itself** | **not tried.** No Windows machine was at hand. The repository's Windows runners belong to shared CI workflows, and running this there would have meant changing one |
| A recording from a radio or an RSP1B | none exists |

Wine is not Windows. Double-clicking, SmartScreen's warning about a downloaded `.bat` and the Microsoft Store's Python are what Wine cannot show.

## Making it again

```bash
python windows-lab/make_package.py
```

```bash
python windows-lab/make_package.py --check
```

The same sources give the same bytes. `app/manifest.json` holds the checksums and the verdicts that the self-test expects.
