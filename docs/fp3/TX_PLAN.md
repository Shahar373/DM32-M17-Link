<!-- SPDX-License-Identifier: MIT -->
# A later HD transmitter, in stages

**Written for the laboratory image, in which the transmitter is locked.** On 23 December 2026 the owner asked for the complete transmitter. Its code exists now, in another image: [FULL.md](FULL.md). T1 is done
(HOST, SIMULATION, BUILD). **T2 to T6 are not approved**; the steps are in [TWO_RADIO_PLAN.md](TWO_RADIO_PLAN.md). In the host code real transmission stays off unless a program asks for it (`HOST_RADIO_TX_ENABLED = False` is the default).

Rules for all stages: one stage, one approval by the owner; a stage starts only when the one before has passed with its evidence filed as HARDWARE; nothing keys without a person who asked for that
transmission; the operator can stop it at any time.

| Stage | Work | Must pass before the next |
|---|---|---|
| T0 | The receive plan's stages A to C. Legal: IMBE, and whether this emission (12.5 kHz, 4FSK, not M17) is allowed where it is used | all passed, written answer |
| T1 | On the computer only: HD framing behind RadioFoundry's **existing** transmit engine, limits, time-out timer and M17 Link's transmit guard. A new switch, off in every profile, which cannot be built together with `RF_LOCK` | every refusal tested: no arm request, wrong band, time-out, low battery, lost cable, mode change, a call being received. Standard profiles byte for byte unchanged |
| T2 | One radio, dummy load, lowest power, 40 ms to 1 s bursts, RSP1B through an attenuator | carrier only while asked for; deviation, bandwidth and spectral mask kept; the time-out timer ends a burst that is stuck |
| T3 | HD LIVE, radio A to radio B, cabled, attenuated | C1 and C4 of the receive plan with a real transmitter; encoder in time (longest step under 10 ms) |
| T4 | HD DATA one way, no answers, from the radio's messenger and then from the computer (HDRAW transmit half). Pulling the cable during an upload | nothing keys after a lost link; the sender says UNKNOWN |
| T5 | **Answers.** A receipt is a transmission that nobody pressed a key for. First the owner decides the rule: off by default, per session, visible on the screen, limited per minute | with receipts off none is ever sent; with them on, turnaround measured and used for the timing; no false DELIVERED in 1,000 transfers with losses |
| T6 | Short supervised test on air, lowest useful power, a permitted frequency, identification as the rules require | the owner decides |

**Not part of this plan:** forwarding HD to Telegram, repeating, beacons, unattended operation.

**Stop for good if** the IMBE review ends with no (HD DATA with text, position and files can continue without IMBE), or T2 cannot keep the mask with the DM-32's modulator.
