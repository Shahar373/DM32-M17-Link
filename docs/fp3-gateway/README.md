<!-- SPDX-License-Identifier: MIT -->
# FP3 gateway, release candidate 1

Branch `integration/fp3-gateway`, from `integration/fp3-hd-lab` @ `36e44c3a6802c56bc1f2f5c2bd398425e9a44150`. The commit that was tested is in the [test report](TEST_REPORT.md).

**For the operator (Hebrew):** [INSTALL_HE.md](INSTALL_HE.md), then [HARDWARE_ACCEPTANCE.md](HARDWARE_ACCEPTANCE.md).

## Verdicts

| Part | Verdict | What is behind it |
|---|---|---|
| Existing RSP1B receive deployment | **Ready to try beside the present one**, with a one-command way back | tests with synthetic IQ; installation rehearsed off the Pi |
| DM32 receive over USB | **Ready for the supervised test**, stage B | simulated radio only |
| Standard M17, both directions | **Ready for the supervised test**, stage C, after B passes | simulated radio only. Voice sending last |
| HD LIVE, both directions | **Not ready.** Receiving with the RSP1B is ready to try; DM32 and sending need firmware (R3) | synthetic IQ, stand-in codec |
| HD DATA, both directions | **Not ready.** Receiving is ready to try with the laboratory firmware or the RSP1B; sending needs firmware and a lock to be opened (R1, R2) | simulated firmware |
| Telegram bridge | **Ready to try** with the operator's own bot. New forwarding is off by default | mock only |
| DM32 and RSP1B together | **Ready for the supervised test**, stage D, first without transmitting | simulated radio with synthetic IQ |

## Documents

- [FEATURE_MATRIX.md](FEATURE_MATRIX.md) – every feature, what it rests on, what blocks it
- [PROTOCOL_COMPATIBILITY.md](PROTOCOL_COMPATIBILITY.md) – protocols, codecs, firmware; what each "sent" state means
- [FIRMWARE_INTERFACE_REQUIREMENTS.md](FIRMWARE_INTERFACE_REQUIREMENTS.md) – R1 to R7, for the firmware session
- [UPGRADE_ROLLBACK.md](UPGRADE_ROLLBACK.md), [KNOWN_ISSUES.md](KNOWN_ISSUES.md), [TEST_REPORT.md](TEST_REPORT.md)
- Pages before and after: [screenshots/before](screenshots/before), [screenshots/after](screenshots/after)
- Example configurations, unit and tool: [`gateway/deployment/oldsdr`](../../gateway/deployment/oldsdr)

## Hand-off

- **Done** (HOST, SIMULATION, SYNTHETIC): see the matrix. **Contracts changed:** none. New endpoints and settings only; earlier configurations load, database schema stays 7.
- **Not done or blocked:** [KNOWN_ISSUES.md](KNOWN_ISSUES.md), B1 to B6.
- **Outside the owned folders:** one line in `tests/tools/test_systemd_units.py`.
- **Needed before anything is called validated:** stages A to D on the real equipment.
- **Next step:** stage A on the Pi.
