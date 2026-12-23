<!-- SPDX-License-Identifier: MIT -->
# Adaptive link

**EXPERIMENTAL, SIMULATION only.** Code: `hdlab/adaptive.py`, simulator `bench/adaptive_sim.py`, tests `tests/test_link.py`.

## Verdict

**Do not build automatic adaptation yet.** The simulation shows it is not worth its complexity on this radio. Since only one waveform is usable, the "profiles" are three code rates within
2 dB of each other, and selective repeat already absorbs that difference.

| Link (40 runs of 10 min) | Fixed MCS 1 | Fixed MCS 2 | Fixed MCS 3 | Adaptive | Changes per minute |
|---|---:|---:|---:|---:|---:|
| steady strong | 2,685 | 3,878 | 5,071 | 5,029 | 0.2 |
| steady weak | 2,268 | 2,479 | 2,291 | 2,261 | 0.0 |
| walking away | 2,580 | 3,592 | 4,541 | 4,512 | 0.4 |
| threshold +-2 dB | 2,125 | 2,692 | 3,094 | 2,331 | 0.23 |
| shadowing 6 dB | 2,159 | 2,996 | 3,785 | 3,271 | 1.11 |
| interference bursts | 2,122 | 3,065 | 4,008 | 2,352 | 2.0 |

User bits per second including turnarounds and answers. Fixed MCS 3 wins or ties everywhere except on a steadily weak link, where MCS 2 is 8 % better. The controller lost about 40 % to
interference bursts: caution costs more than errors here.

**Recommendation:** operator picks the rate, default MCS 3 for confirmed transfers, MCS 2 when the operator marks the link as weak. Unconfirmed bursts and control use MCS 1's
coding. Return to this subject only if hardware with several real bandwidths appears.

## Design, for that case

### Control mode
Headers and answers are always sent in the most robust format (header twice, 45.6 dB-Hz). It never changes, so two stations can always talk about their settings.

### Capabilities
A control header with operation 3 carries: protocol version, bitmap of rates, bitmap of codecs, largest object, whether receipts are on. It is sent **only** inside a transfer the operator
started, or as the answer to one with receipts on. Another version, or silence, leaves the control mode only.

### Deciding
| Input | Use |
|---|---|
| Frame loss from the bitmap | main input; above 30 % go down one step |
| Decoder corrections turned into C/N0 by the simulated table | needed to go up: 3 dB above the next rate's threshold |
| RSSI | **never enough to go up**. It does not see interference, and the DM32's is not calibrated |
| No answer | first time one step down, second time control mode |

- **Hysteresis:** up needs three good reports in a row; a rate that failed is barred for 20 s, doubling to 320 s.
- **Stale:** after 60 s without a report, control mode.
- **Asymmetric:** each direction has its own controller. The receiver reports, the sender decides.
- **Manual:** kept as chosen, limited only by what the other end supports.

The C/N0 estimate is assumed ±0.7 dB accurate in the simulation. **Not verified** on any radio.

### Safety
- The controller returns a rate. It has no access to PTT and creates no burst: no probes, no beacons, no keep-alive.
- It never changes power, frequency or bandwidth.
- Every burst still passes the TX gate, busy check and time-out timer.
