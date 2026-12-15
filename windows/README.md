# M17Link applications on Windows

Double-click launchers for Windows 10/11 x64 with Python 3.12 64-bit (Phase 16.2F). They work from a folder whose
path has spaces or Hebrew letters, need no administrator rights and install nothing system-wide: the packages go
into `%LOCALAPPDATA%\M17Link\venv-apps`, data and logs into `%LOCALAPPDATA%\M17Link`.

| Launcher | What it does |
|---|---|
| `VERIFY.bat` | Checks Python, the environment, the packages, the native library and the ports. Changes nothing. |
| `INSTALL.bat` | Creates the isolated environment and installs the packages (offline from a `wheels` folder if there is one). |
| `STUDIO.bat` | M17Link Studio. The Home tab starts, checks and stops the Station Map, Home Station and Gateway. |
| `SIMULATION.bat` | Studio with the integrated offline simulation running and the Station Map open. |
| `STATION_MAP.bat` | The Station Map with real receivers only (127.0.0.1:8417). |
| `HOME_STATION.bat` | The Home Station on this computer (needs its configuration file). |
| `DIAGNOSTICS.bat` | The checks and the service states, written to a text file. |
| `RUN_TESTS.bat` | The application test suites (developer setup with pytest). |
| `OPEN_DATA.bat`, `OPEN_LOGS.bat` | Open the data or the log folder. |
| `SUPPORT_REPORT.bat` | A ZIP for a bug report: versions, states, the last log lines with tokens removed. No databases. |

Every launcher calls `tools\apps\m17link_apps.py`, which also runs on Linux and macOS
(`python tools/apps/m17link_apps.py --help`). Nothing here opens a serial port, talks to an SDR or a radio, or
transmits. Set `M17_NOPAUSE=1` to keep a window from pausing on an error (scripts, CI).

Hebrew guide: [docs/phase16-2/WINDOWS_INSTALLATION_HE.md](../docs/phase16-2/WINDOWS_INSTALLATION_HE.md).
