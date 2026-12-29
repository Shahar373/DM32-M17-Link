<!-- SPDX-License-Identifier: MIT -->
# The Windows laboratory, version 4.0

| | |
|---|---|
| **File** | [`LRD-LAB-4.zip`](LRD-LAB-4.zip), in the repository at `research/lrd/signal-lab/phase4/windows-lab/`, branch `research/lrd-signal-lab` |
| **SHA-256** | in [`LRD-LAB-4.zip.sha256`](LRD-LAB-4.zip.sha256) |
| **Needs** | 64-bit Python 3.11 or newer; the internet once, for numpy and scipy |
| **Holds** | software only: no firmware image, nothing that opens a radio or an SDR, nothing that sends |

Unpack, open `START_HERE_HE.html` (Hebrew), double-click `START_LAB.bat`.

New since phase 3's package, which stays where it was:

| | |
|---|---|
| `CHECK_LOAD.bat before.txt after.txt` | how busy the radio's processor was, from two saved texts of the debug link. Without files: an example marked SYNTHETIC |
| `docs/TIMING_FORM.txt` | what to note down in such a measurement. No such measurement exists yet |
| `PROVENANCE.txt` | where every part comes from, and how to check the file |

The analysis itself is phase 3's, file for file.

## Is it the right file?

In PowerShell, in the folder of the ZIP:

```powershell
Get-FileHash LRD-LAB-4.zip
```

Compare with the `.sha256` file. Inside the unpacked folder this compares every file with the list in `app/manifest.json`:

```bat
START_LAB.bat check
```

## Making it again

From `research/lrd/signal-lab`, with numpy and scipy installed. The same sources give the same bytes.

```bash
python phase4/windows-lab/make_package.py
```

```bash
python phase4/windows-lab/make_package.py --check
```

## Tried, and not tried

| | Result |
|---|---|
| Linux, fresh folder, self-check, load example | works (`tests/test_package.py`) |
| Wine 9 with Python 3.12 for Windows: self-check, load example, files with a space in their name | works |
| **Windows itself** | **not tried.** Double-click, SmartScreen's warning and the Store's Python are open |
| Real recordings, real time counters | none exist |
