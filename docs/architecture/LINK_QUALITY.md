# Link quality (Phase 11)

Status: **design.** Uses only metrics that exist today; nothing below invents a measurement.

## 1. What is actually available

| Metric | Source today | Where it is visible | Notes |
|---|---|---|---|
| RSSI (dBm) | radio core; VD echo carries `rssi_dbm` (−32768 = unknown) | Radio health screen, Link test results, Studio Radio health | per packet only where the radio reports it |
| FEC corrected bits / Viterbi metric | M17Link Core receiver (`FecStats`) | Studio dashboard (SDR/recordings), not over KISS | the radio's own decoder does not export it over KISS |
| BER | Link test pattern (measured), FEC-based estimate (SDR path) | Link test | measured only during a link test |
| Frame loss | stream FN gaps; RxLoss events | host side | DATA ONLY counts whole-datagram rejects (`rx_rejected`) |
| CRC failures | packet CRC flag (`RxPacket.crc_ok`), DATA ONLY CRC | host side | |
| Packet delivery ratio, RTT | Link test (echo) | Link test | |
| Last heard | Messenger contacts (`last_heard`) | Studio Conversations, radio Stations screen | |
| Consecutive successes/failures, last delivery | Messenger states with receipts | host | derived |
| SNR | **not available** from the DM32 | — | do not display |

## 2. Per-station record

```
Station {callsign, last_rssi, avg_rssi, min_rssi, max_rssi, last_heard, rx_packets, lost_packets, crc_failures,
         fec_corrections|null, score|null, last_successful_delivery, consecutive_ok, consecutive_fail}
```
`null` means "not reported", never 0. Windows: last message, last 10 messages, last 60 s, session.

## 3. Score

A label only when enough data exists (≥ 3 messages in the window): `delivery = ok/(ok+fail)` over the window, and
RSSI where present. EXCELLENT ≥ 0.95 and RSSI ≥ −100 dBm; GOOD ≥ 0.85; FAIR ≥ 0.6; POOR below; UNAVAILABLE without
data. Thresholds are placeholders until field calibration at known distances. **No distance estimate from RSSI.**

## 4. Next steps

1. Studio: per-station table fed by Messenger events and Link test echoes (Claude).
2. Per-message RSSI on the radio: needs the radio to attach RSSI to received VD messages (ChatGPT; RAM: 2 B per
   stored message).
3. Field calibration (Shahar): link tests at known distances and antennas; store raw results with the firmware hash.
