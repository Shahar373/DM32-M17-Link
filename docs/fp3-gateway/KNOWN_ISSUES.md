<!-- SPDX-License-Identifier: MIT -->
# Known issues and blockers

## Blocked by something outside this branch

| # | What does not work | Why | Who |
|---|---|---|---|
| B1 | HD DATA sending through a real DM32 | the firmware `m17link-fp3-full` has not run on a radio. The gateway's side is complete: `[hddata] transmit` and `real_transmit`, off by default | firmware session, then the supervised test |
| B2 | HD LIVE through the DM32, both ways | the same firmware, untested. The cable's data line is also the PTT line; whether calls can cross it without latching the line is **not known** (stage E) | firmware session, then the supervised test |
| B3 | Live push-to-talk as standard M17 through a radio | the KISS voice stream takes finished recordings only. As HD LIVE it is complete, see B2 | firmware |
| B4 | Hearing and speaking HD LIVE, IMBE messages | the IMBE codec is not distributed. Build it yourself and name it in `gateway.env` | operator |
| B5 | Noticing a changed channel on the DM32 | the radio does not report it. **When armed, the gateway transmits on whatever channel the radio is set to** | firmware (R7) |
| B7 | Firmware before contract revision 4: **stopping a text that already waits in the radio while a call comes in.** The stop is sent after the call; the text may leave in between | writing during a reception can latch the PTT line ([RADIO_STOP.md](RADIO_STOP.md)). Revision 4 waits 1 s after a reception (S3). Older: TX inhibit on the radio | update the firmware |
| B8 | Firmware before revision 4: HD DATA to a gateway that is armed for M17 but may not send HD DATA gets no answer (INT-01): the file arrives, its sender sees "unknown" | the radio leaves the answer to an armed computer. Solved with revision 4 (S6) | update the firmware |
| B9 | Firmware before revision 4: "transmitted" for M17 texts means "the radio has it" (INT-03) | firmware up to revision 3 does not report the end of a packet (S1, S2) | update the firmware |
| B6 | DATA ONLY over a radio | there is no interface to the radio for it | firmware |

## Limits of this branch

- **Never run on hardware.** Not on the Pi, not with either DM32, not with the RSP1B. The RSP1B receive path that is in use today is the only part with hardware evidence.
- `m17gw` was rehearsed with a stand-in for systemctl. The unit was checked by tests, not by a running systemd.
- The RSP1B beside a transmitting DM32 has not been measured: overload, recovery time, and whether the input survives. See the acceptance list, D4.
- While the gateway's HD LIVE call or HD DATA burst is on air, a press of the radio's PTT is not noticed. A call ends for lack of audio, 0.9 to 1.1 s later in simulation; a burst goes on to its end, up to 2.6 s. The PTT may need a release and a new press ([PTT_TIMING](../fp31/PTT_TIMING.md)). TX inhibit and
  Disarm in the radio's menu work at once.
- During a call that the radio hands over, the gateway writes nothing. Messages wait for its end, and so does a stop.
- FP2.1 and `m17link-fp3-base` are disarmed by the gateway but do not take back a text that they already have. The page warns for as long as it may still leave.
- An FP2.1 program does not start with a configuration that has `[hddata]` or `[hdlive]`. `m17gw` checks this before it stops anything; `systemctl` does not.
- The CPU cost of HD LIVE and HD DATA reception on the Pi 5 is not measured. Both are off by default.
- Signal levels from the RSP1B are not calibrated in dBm, and the pages say so. In dual mode the better copy of a call is the one with fewer missing frames.
- In dual mode a text that only the RSP1B heard appears up to 2 seconds later: it waits for the DM32's copy.
- Live listening has no echo control and about 0.3 s delay. The microphone needs HTTPS (Tailscale Serve gives it) or localhost.
- A message ID is not proof of a sender. Any station can use any callsign.
- `m17gw build` needs the Internet for the web page's packages, and `install` for the Python packages. For a Pi without Internet: `make-release.sh --wheels --python 3.13`. That
  variant was not tried here.

## Requests to other sessions

- **SDK, two shared files are changed on this branch and need their owner's review** (commit `fcaf8ac`, findings of the independent review; an isolated adapter was not possible, since the
  behaviour is inside the shared classes):
  - `host/sdk/python/m17link/transport.py`: DTR and RTS are set inactive before the port is opened, not a moment after. On the DM32's cable they are next to the PTT line. To be checked with stage B2.
  - `host/sdk/python/m17link/apl.py`: a sender that restarts with a number the receiver remembers is no longer taken for a repeat (APL-01). Tests: `tests/sdk/test_apl_restart.py`.
- **SDK** (`host/sdk/python/m17link/messenger.py`): keep the destination in `HostMessage`. The gateway now takes it from the packet itself.
- **CI** (shared workflows, not changed): `gateway/tests/integration/test_oldsdr_tool.py` needs cmake, a C compiler and PyPI, and takes about a minute.
- `tests/tools/test_systemd_units.py`: one line added, to list the new user unit, as the test itself asks.
