# Phase 16.2: what still needs real hardware or a real computer

Nothing in Phase 16.2 ran on a Raspberry Pi, a radio, an SDR or an end user's Windows PC. Each item below says what to
run, what proves it, and which Phase 16.2 result it would upgrade from HOST/SIMULATION to HARDWARE. The operator
runs these; an agent must not (AGENTS.md hard rules).

## Raspberry Pi 5

| # | Check | How | Pass when |
|---|---|---|---|
| P1 | 24 h validation of the installed services | `python3 tools/phase16_2/pi_validation.py run --attach --hours 24 --out ~/m17link-validation`. Interrupt it once (Ctrl+C or a reboot) and start the same command again | `summary.md` label HARDWARE; no restarts; RSS floor slope under 1 MB/h per service; fds and threads flat; health p95 under 200 ms; no throttling flags |
| P2 | 24 h simulated deployment on the Pi | the same with `--simulated` | label "SIMULATION (on a Raspberry Pi)"; same limits |
| P3 | systemd units load | `systemd-analyze verify /etc/systemd/system/m17link-*.service`; `systemd-analyze security m17link-home.service` | no errors; exposure level not worse than "MEDIUM" |
| P4 | Station Map as a service | install `station_map/deploy/m17link-station-map.service` as its header says | `systemctl status` active; `curl 127.0.0.1:8417/api/v1/health` 200 |
| P5 | Memory limits hold | watch `systemctl show -p MemoryCurrent` during P1 | every service stays under its MemoryHigh |
| P6 | Restart after power loss | pull the power during P1, boot, resume the runner | services come back; the runner reports one monitoring gap; databases pass `integrity` |
| P7 | Gateway and Home Station on one Pi with one radio | gateway `[radio] lock_dir = /run/m17link` (needs the gateway user in the m17link group) | a second program that opens the same port is refused with the owner's name (IR-9) |
| P8 | Thermal | P1 with the case closed | `thermal.max_c` under 80 °C, no `0x...` throttling flags |

## Windows PC

| # | Check | How | Pass when |
|---|---|---|---|
| W1 | Install as a normal user whose user name has Hebrew letters | `windows\VERIFY.bat`, `windows\INSTALL.bat` | `RESULT: OK` or WARN only for PySide6 when skipped |
| W2 | Studio integrated simulation | `windows\SIMULATION.bat` | the three cards show Running/Connected and SIMULATION; the map opens; closing Studio stops all three (Task Manager shows no python.exe left) |
| W3 | Port conflict | start another program on port 8417 first, then W2 | Studio uses another port for the simulation and says so; the other program keeps running |
| W4 | Antivirus | W1 and W2 with Microsoft Defender on | no quarantine; first start under 30 s |
| W5 | Offline install | W1 with the network off and a `wheels` folder | installs from `wheels` |
| W6 | Support report | `windows\SUPPORT_REPORT.bat` | the ZIP has no token, no database, no configuration file |

## Radio, SDR and RF (not in Phase 16.2)

Phase 16.2 changes no firmware, transmits nothing and opens no device. Station Map and Home Station results with a
real receiver (multi-receiver duplicates, GPS loss, real timestamps) remain the Phase 16 hardware items in
[../phase16/HARDWARE_CHECKLIST.md](../phase16/HARDWARE_CHECKLIST.md).
