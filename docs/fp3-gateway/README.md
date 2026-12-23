<!-- SPDX-License-Identifier: MIT -->
# FP3 gateway, release candidate 1

Branch `integration/fp3-gateway`, from `integration/fp3-hd-lab` @ `36e44c3a6802c56bc1f2f5c2bd398425e9a44150`. The commit that was tested is in the [test report](TEST_REPORT.md).

**For the operator (Hebrew):** [INSTALL_HE.md](INSTALL_HE.md) (Raspberry Pi 5 deployment and migration), then [HARDWARE_ACCEPTANCE.md](HARDWARE_ACCEPTANCE.md).
One read-only diagnostic of the Pi: [`deploy/m17diag`](deploy/m17diag).

## Verdicts

| Part | Verdict | What is behind it |
|---|---|---|
| Existing RSP1B receive deployment | **Ready to try beside the present one**, with a one-command way back | tests with synthetic IQ; installation rehearsed off the Pi |
| DM32 receive over USB | **Ready for the supervised test**, stage B | simulated radio only |
| Standard M17, both directions | **Ready for the supervised test**, stage C, after B passes, and stage F before the gateway is trusted to stop the radio | simulated radio only. Voice sending last |
| HD LIVE, both directions | **Complete in software, waits for firmware on a radio.** Through the DM32's cable: receive, record, Telegram, push-to-talk, recorded voice. Through the RSP1B: receive. Needs an IMBE library that you supply | simulated radio, synthetic IQ, stand-in codec |
| HD DATA, both directions | **Complete in software, waits for firmware on a radio.** Sending through a real radio is the operator's setting `real_transmit`, off by default | simulated radio |
| Telegram bridge | **Ready to try** with the operator's own bot. New forwarding is off by default | mock only |
| DM32 and RSP1B together | **Ready for the supervised test**, stage D, first without transmitting | simulated radio with synthetic IQ |

## Documents

- [FEATURE_MATRIX.md](FEATURE_MATRIX.md) – every feature, what it rests on, what blocks it
- [PROTOCOL_COMPATIBILITY.md](PROTOCOL_COMPATIBILITY.md) – protocols, codecs, firmware; what each "sent" state means
- [FIRMWARE_INTERFACE_REQUIREMENTS.md](FIRMWARE_INTERFACE_REQUIREMENTS.md) – the requests to the firmware and their answers
- [RADIO_STOP.md](RADIO_STOP.md) – what Disarm, inhibit, Cancel and shutdown do at the radio, and when a stop is "confirmed"
- [HD_VOICE_TRANSPORT.md](HD_VOICE_TRANSPORT.md) – how the gateway uses HD LIVE over the cable
- [UPGRADE_ROLLBACK.md](UPGRADE_ROLLBACK.md), [KNOWN_ISSUES.md](KNOWN_ISSUES.md), [TEST_REPORT.md](TEST_REPORT.md)
- Pages before and after: [screenshots/before](screenshots/before), [screenshots/after](screenshots/after)
- Example configurations, unit and tool: [`gateway/deployment/oldsdr`](../../gateway/deployment/oldsdr)

## Hand-off

- **Done** (HOST, SIMULATION, SYNTHETIC): see the matrix. **Contracts changed:** none by this branch; it follows host contract revision 4 of the firmware (`0716e5f`), and still works with older firmware, which cannot take a packet back ([RADIO_STOP.md](RADIO_STOP.md)). New endpoints and settings only; earlier configurations load, database schema stays 7.
- **Not done or blocked:** [KNOWN_ISSUES.md](KNOWN_ISSUES.md), B1 to B9. The firmware image `m17link-fp3-full` exists in simulation only.
- **Outside the owned folders:** `host/sdk/python/m17link/transport.py` and `apl.py` with a test ([for their owner to review](KNOWN_ISSUES.md)); a line in `tests/tools/test_systemd_units.py`; copied unchanged from the firmware branch (`11aa03f`): `hddata/m17link_hd`, its tests and the contract pages.
- **Needed before anything is called validated:** stages A to F on the real equipment.
- **Next step:** stage A on the Pi.
