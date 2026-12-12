# RF Link Tester

*Tools > M17 host link > Link test.* Measures an M17 packet link between this radio and one cooperating station
running the same firmware: packet error rate, bit error rate, RSSI, round-trip time, goodput, and (for 1600 voice
received) audio frame continuity. Host-verified only: the engine in `firmware/apps/m17l_lt.[ch]` has unit tests, and
uiSim runs it end to end against a simulated peer. **No figure from a simulation or replay is an RF measurement.**

## 1. How a test runs

1. The operator picks the peer station, the number of packets (10–200; the engine caps at 500), the interval (1–10 s;
   at least 1 s) and the test bytes per packet (8, 40 or 80).
2. *Start test (transmits)* opens a question: "Transmit N test packets to PEER over T s?" with the reminder to use only
   a cooperating station and a frequency the operator may use. **No** is the first row and the focus; BACK is No.
   Yes is accepted only from the radio's own keys: keys injected by a host (debug link) are refused.
3. Each packet is a VD `link test` message (sequence number, send time, PRBS-9 pattern seeded from the sequence)
   in a RAW packet, through the radio core's normal message request and every TX check. A refused packet is counted
   ("refused") and the run continues at the next interval.
4. A run stops after its packets, after 10 minutes at most, or on *Stop the test*.

## 2. The responder

*Answer a peer's test* lets this radio echo test packets addressed to it. It is the one place where the firmware
sends packets that the operator does not trigger one by one, so it is boxed in:

- turned on only through the same No-first question, with the radio's own keys;
- switches itself off after **10 minutes**;
- answers at most **500** packets per session and at most **one every 500 ms**; anything beyond is counted as
  limited, not sent;
- answers only `link test` messages addressed to this radio's own callsign, never broadcasts;
- every echo goes through the radio core's TX checks (refused echoes are counted);
- off at every power-up.

Echo body: sequence, the original send time, the RSSI it heard (-32768: unknown), and the bit errors it found in that packet's pattern.

## 3. Metrics

| Metric | From | Unavailable when |
|---|---|---|
| sent / refused / echoes | the run | — |
| round-trip loss | 1 − echoes / sent (losses either way) | nothing sent |
| RTT avg/min/max | send time to echo (16 in flight tracked) | no echo |
| received / lost / duplicates / reordered, PER | test packets received from the peer (sequence gaps) | nothing received |
| BER | PRBS-9 pattern compared bit by bit | no pattern bits received |
| RSSI avg | the receiver's RSSI when each packet arrived | the radio reports none |
| frequency error | — | **always on this radio**: the radio core reports no frequency error, shown as unavailable |
| goodput | correct pattern bits per second, first to last packet received | nothing received |
| audio continuity | 1600 voice frames received / (received + lost) | no 1600 voice received |

On the radio the body shows the summary; the full set is in the Debug Link and Web Control view (`lt.*`).

## 4. Reports and offline replay

`python -m m17link.health --radio URL --report linktest.json` saves the radio's current results;
`python -m m17link.health --replay dump.txt --report linktest.csv` rebuilds a report from a saved view dump or a
JSONL health log, without a radio. Studio's *Link test* tab reads, replays and exports the same report. Every report
carries its source (`radio`, `simulation`, `replay`); a replay restates the radio's figures and adds none.

## 5. Not done

- No over-the-air run between two radios yet. Physical tests follow the operator plan: receive-only first, then a
  separately authorised transmit test into a dummy load in an isolated lab, with the operator starting each run.
- Frequency error needs a source in the radio core; until then it stays unavailable.
