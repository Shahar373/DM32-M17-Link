# M17Link on Windows x64

**Status: BUILD_VERIFIED.** The package is cross-built with MinGW-w64 and checked as PE32+ x86-64 images that import
only `KERNEL32.dll` and `msvcrt.dll`. CI also builds the C core with MSVC and runs its unit tests and a CLI round trip
on `windows-2022`. **Nobody has run this package on a Windows PC yet.**

## Get it

```bash
tools/scripts/package_windows.sh
```

This writes `build/packages/M17Link-<version>-windows-x64.zip` and its `.sha256` file. The CI job `windows-package`
uploads the same zip as an artifact. Building twice from the same sources gives the same SHA-256.

Check the download in PowerShell before unpacking:

```bash
Get-FileHash .\M17Link-0.1.0-windows-x64.zip -Algorithm SHA256
```

The hash must equal the `.sha256` file. After unpacking, `SHA256SUMS.txt` lists every file inside.

## What is inside

| path | what | needs |
|---|---|---|
| `bin\m17link.exe` | CLI: `gen` (synthetic M17 IQ, symbols or audio), `decode` (recordings), KISS tools | nothing |
| `sdk\c` | headers, `libm17link.dll`, import library `libm17link.dll.a` (MinGW; MSVC can link the DLL through a `.def`/`lib /def`) | a C compiler |
| `sdk\python` | Python SDK; the DLL is bundled inside `sdk\python\m17link` | Python 3.9+, `numpy` for some tools |
| `studio`, `run_studio.bat` | M17Link Studio | Python 3.9+, `py -3 -m pip install PySide6 numpy` |
| `m17kiss.bat`, `tools\m17kiss.py` | read-only diagnostics against a TNC on a COM port | Python 3.9+, `pyserial` |
| `onair\m17link-m17-<version>.onairplugin` | OnAir plugin (Windows DLL and Linux .so) | OnAir 4.3.0 or later: [ONAIR.md](ONAIR.md) |

Codec 2 voice is optional. The core loads `libcodec2.dll` or `codec2.dll` at run time, from the DLL search path or
the path in `M17LINK_CODEC2`. Codec 2 is LGPL and is not shipped in the package.

## First checks (no radio, no transmission)

```bash
bin\m17link.exe gen --mode packet --text "hello" --format cf32 --rate 48000 --out test.cf32
```

```bash
bin\m17link.exe decode --in test.cf32 --rate 48000
```

The second command must report `packets ok=1` and the text `hello`. This only proves the host software; it says nothing about a
radio.

## Connecting a DM32 (later, on the bench)

The radio's host link is a USB serial port (a COM port on Windows). Use it only with the readiness checklist in
`docs/hardware/`. Host TX stays off until the operator answers **Yes** on the radio's own screen; the PC cannot
enable it.
