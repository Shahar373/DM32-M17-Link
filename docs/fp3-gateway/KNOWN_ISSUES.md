<!-- SPDX-License-Identifier: MIT -->
# Known issues and blockers

## Blocked by something outside this branch

| # | What does not work | Why | Who |
|---|---|---|---|
| B1 | HD DATA sending through a real DM32 | the firmware's HD transmitter is on another branch and untested on a radio, and `HOST_RADIO_TX_ENABLED` is locked in the shared package | firmware and `hddata/` (R1, R2) |
| B2 | HD LIVE through the DM32, both ways | voice does not cross the cable, by the firmware's decision. The radio speaks and hears it itself; a computer hears it through the RSP1B | not planned (R3) |
| B3 | Live push-to-talk through a radio | the same, or a paced voice call over KISS. The simulated version is complete | firmware |
| B4 | Hearing HD LIVE and IMBE messages | the IMBE codec is not distributed. Build it yourself and name it in `gateway.env` | operator |
| B5 | Noticing a changed channel on the DM32 | the radio does not report it. **When armed, the gateway transmits on whatever channel the radio is set to** | firmware (R7) |
| B6 | DATA ONLY over a radio | there is no interface to the radio for it | firmware |

## Limits of this branch

- **Never run on hardware.** Not on the Pi, not with either DM32, not with the RSP1B. The RSP1B receive path that is in use today is the only part with hardware evidence.
- `m17gw` was rehearsed with a stand-in for systemctl. The unit was checked by tests, not by a running systemd.
- The RSP1B beside a transmitting DM32 has not been measured: overload, recovery time, and whether the input survives. See the acceptance list, D4.
- The CPU cost of HD LIVE and HD DATA reception on the Pi 5 is not measured. Both are off by default.
- Signal levels from the RSP1B are not calibrated in dBm, and the pages say so. In dual mode the better copy of a call is the one with fewer missing frames.
- In dual mode a text that only the RSP1B heard appears up to 2 seconds later: it waits for the DM32's copy.
- Live listening has no echo control and about 0.3 s delay. The microphone needs HTTPS (Tailscale Serve gives it) or localhost.
- A message ID is not proof of a sender. Any station can use any callsign.
- `m17gw build` needs the Internet for the web page's packages, and `install` for the Python packages. For a Pi without Internet: `make-release.sh --wheels --python 3.13`. That
  variant was not tried here.

## Requests to other sessions

- **SDK** (`host/sdk/python/m17link/messenger.py`): keep the destination in `HostMessage`. The gateway now takes it from the packet itself.
- **CI** (shared workflows, not changed): `gateway/tests/integration/test_oldsdr_tool.py` needs cmake, a C compiler and PyPI, and takes about a minute.
- `tests/tools/test_systemd_units.py`: one line added, to list the new user unit, as the test itself asks.
