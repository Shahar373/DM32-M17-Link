# Adaptive transport: packet vs stream, fragment size

Status: research result at MODEL level, plus an EXPERIMENTAL policy. No radio measurement exists yet. Manual
selection stays the default in Studio and the SDK; the policy only proposes.

Generated tables: [ADAPTIVE_TRANSPORT_DATA.md](ADAPTIVE_TRANSPORT_DATA.md)
(`python3 tools/benchmark/adaptive_transport.py --validate --out docs/development/ADAPTIVE_TRANSPORT_DATA.md`).

## What was modelled

One confirmed APL message (file), as APL sends it:

1. every pending fragment goes out, one transmission each;
2. the last one carries the ACK request;
3. the receiver answers with a bitmap after `ack_delay`;
4. if the request or the ACK is lost, the sender waits `ack_timeout` and sends a query;
5. the missing fragments are sent again.

Inputs:

| Input | Values swept |
|---|---|
| File size | 4, 25, 100 KB |
| Bearer | DATA ONLY stream (16 B per 40 ms frame, 80 ms lead-in); M17 packet (25 B per frame, 120 ms preamble/LSF/EOT) |
| Fragment MTU | stream 256 … 3836 B; packet 128 … 822 B |
| Frame loss | 0 … 5 % per 40 ms frame, independent |
| Burst loss | Gilbert-Elliott, the same 1 % mean, bursts of 5 and 25 frames |
| Corruption | modelled as loss: the transfer CRC-16 or packet CRC drops the fragment. The undetected remainder is APL's CRC-32 job, exercised by the fault campaign, not here |
| Per-transmission overhead | 0.05 … 2 s (key-up, RX→TX switch, listen-before-talk, the host's completion wait) |
| ACK delay | 0 (automatic) … 15 s (the operator presses Send) |

Three tools, checked against each other:

| Tool | Agreement |
|---|---|
| `m17link.transport_model.expected_time()` closed form | reference |
| Monte Carlo of the same round structure (`adaptive_transport.simulate`) | within 1 % at ≤ 0.1 % loss, 4 % at 0.5 % |
| Real threaded APL stack on the time-scaled frame bearer (`file_transfer.py`) | the model is 0–12 % optimistic: the stack pays a scheduler tick and a guard per transmission |

## Findings

1. **Per-transmission overhead decides packet vs stream; frame loss comes second.** M17 packet frames carry 25 B
   of data and stream frames 16 B, so packets need about 36 % less air time per byte. The stream's only advantage is
   fewer transmissions (3836 B vs 822 B fragments). With no loss, the stream wins only when each transmission costs
   more than **0.76–0.79 s** of overhead (4–100 KB files). At 0.1 % frame loss that threshold rises to 1.5–1.7 s;
   at 0.3 % it is 3.3–4.1 s; at 1 % packets win up to 5 s.
2. **With the 0.15 s turnaround assumed so far, packets are faster at every loss level** (100 KB: 200 s vs 263 s
   clean). The earlier statement that "streams are faster on a clean channel" holds only above about 0.8 s of
   overhead per transmission. Which side of that line the DM32 is on is unknown until measured.
3. **Fragment size matters more than bearer once loss appears.** A 3836 B stream fragment is 241 frames: at 1 %
   frame loss only 9 % of them arrive whole and a 25 KB file fails 57 % of the time within the retry limit, the
   real-time two-radio simulation agrees. The best stream MTU steps down from 3836 to 1024 B at 0.1 % loss, to 512 B
   at about 0.3 % and to 256 B at about 1 %. For packets, 822 B stays best up to about 1 %, then 512 and 256 B.
4. **Burst loss at the same mean is gentler on long fragments.** Losses bunch inside fragments that are already
   lost. At a 1 % mean, a 3836 B stream needs 659 s with independent loss and 83 s with 25-frame bursts. Packets
   of 822 B are the fastest of the configurations tried in every case.
5. **ACK delay** (manual acknowledgements, Q-4) adds the delay once per round. At 0.3 % loss 25 KB goes from 57 s
   to 91 s with a 15 s operator delay. It does not change the best choice.

There is no single loss threshold to hard-code (the brief's "don't hard-code 0.5 %"): the crossover moves with the
overhead and the file size, and the tables give it for each.

## What was implemented

* `m17link.transport_model`: air time, fragment plan, `expected_time()`, `choose()` (EXPERIMENTAL), and
  `LossEstimator` (per-frame loss from fragments sent vs re-sent, with a prior).
* `apl.Endpoint(fragment_mtu=…)`: send fragments smaller than the bearer MTU. Receivers need no change and no
  setting. Backward compatible: the default is the bearer MTU.
* `FileTransferSession.connect(fragment_mtu=…)` and `suggest(size, overhead_s=0.15)`. Studio's Files tab adds a
  "Fragment size" selector and a grey "Suggestion" line that names the assumption ("assuming 0.15 s per
  transmission, not measured on the DM32"). Nothing switches automatically.

## What has to be measured on the radio (Shahar)

The one number that flips the decision is the per-transmission overhead on the DM32. That is the time from the
end of one transmission's last frame to the start of the next transmission's first frame, including the radio's
TX/RX switch, the host completion wait and listen-before-talk. Measure it for packets and for DATA ONLY streams:
10 back-to-back transfers each, timestamps from the host log and from a second receiver. Then rerun
`adaptive_transport.py` with that value (`overhead_crossover()`) and set the policy's default. Frame loss at
typical link margins gives the second input.

## Tests

* `tests/tools/test_adaptive_transport.py`: closed form vs Monte Carlo (9 cases, 6 % tolerance), the policy's MTU
  steps, the overhead crossover range, burst vs independent loss, estimator convergence, APL `fragment_mtu` end to
  end over the two-radio simulation.
* `tests/sdk/test_file_session.py::test_fragment_size_choice_and_experimental_suggestion`.
