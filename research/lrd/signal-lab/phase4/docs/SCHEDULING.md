<!-- SPDX-License-Identifier: MIT -->
# Three ways to share the processor

**Result: none of the three keeps every block under 30 %, and by this estimate the ordinary modem alone does not either.** Averages stay under 30 % with full parallel reception at both speeds anybody has measured on this processor, but not by the harshest rule. Only a radio can settle it.

- **A, full parallel:** every block goes to both receivers. Simplest, loses nothing.
- **B, hierarchical:** the search looks at every third position until something looks promising, then at all of them for half a second.
- **C, rest:** LRD gets no samples while HD DATA has a confirmed header and its burst goes on. Afterwards the missing time is a gap like any other.

## How the numbers were made

Candidate 4's receive chain and LRD were compiled by the radio's compiler and run instruction by instruction on the same samples. Instructions are **COUNTED**. Cycles are an **ESTIMATE** between two rules, one kind and one harsh.

New in phase 4 is an anchor. RadioFoundry once timed its soft modem on a radio of this platform, on noise: 8.5 % of the processor. Counting the same function gives 7.9 % by the kind rule and 13.7 % by the harsh one. So the truth lay near the kind rule, at 1.29 cycles an instruction ([anchor.csv](../results/anchor.csv)). The column "anchored" uses that place between the rules. It is one point, from another build and another profile.

A second measured point is less kind: Codec 2, 1.18 million instructions in 11.4 ms with interrupts masked, 1.62 cycles an instruction (`CODEC2_FIRMWARE_STUDY.md`, a third party's measurement). **If LRD and the modem ran like that code, every anchored figure below would be a quarter higher**: strategy A on noise about 26 % instead of 20.5. LRD's own code has never been timed.

A block is 32 ms. Ten scenes, four stretches of 24 s each, the same samples for all strategies.

## Load of both together, percent of a block

| On the air | Strategy | Mean, anchored | Mean, harsh | 99 % of blocks under, anchored | Longest block, anchored | Longest, harsh |
|---|---|---:|---:|---:|---:|---:|
| Noise | no LRD | 12.0 | 19.4 | 27.8 | 42.7 | 68.9 |
| | A, C | 20.5 | 32.4 | 36.6 | 51.5 | 82.4 |
| | B | 16.8 | 26.7 | 32.2 | 46.0 | 73.5 |
| HD DATA texts, close together | no LRD | 12.2 | 19.5 | 23.1 | 49.8 | 89.7 |
| | A | 20.7 | 32.5 | 31.3 | 58.6 | 103.3 |
| | B | 16.8 | 26.5 | 28.0 | 58.8 | 103.5 |
| | C | 17.7 | 27.8 | 31.3 | 58.6 | 103.3 |
| | B and C | 15.3 | 24.2 | 29.0 | 54.1 | 96.3 |
| HD DATA, long bursts | no LRD | 7.3 | 11.6 | 15.1 | 42.8 | 68.9 |
| | A | 15.6 | 24.3 | 23.9 | 51.6 | 82.4 |
| | C | 8.1 | 12.9 | 22.5 | 48.7 | 77.9 |
| HD DATA over the end of an LRD burst | no LRD | 11.2 | 18.1 | 23.2 | 50.9 | 80.5 |
| | A | 17.8 | 28.3 | 32.0 | 59.7 | 94.0 |
| | C | 17.1 | 27.3 | 31.9 | 59.7 | 94.0 |

All ten scenes: [joint_cost.csv](../results/joint_cost.csv). LRD alone by state: [joint_states.csv](../results/joint_states.csv).

**What the longest blocks are.** Not LRD. They are blocks in which the ordinary modem runs its own error correction, sometimes several times, because a sync was found, often a false one in noise. That happens in 0.0 to 0.6 % of blocks. LRD adds about 9 points to such a block.

**Does it break the receive path?** Not by this estimate. The ring holds two blocks, 64 ms. The two longest neighbours together take at most 46 ms by the harsh rule ([joint_pairs.csv](../results/joint_pairs.csv)). That counts these two receivers only, not what interrupts them.

**Phase 3's 41 %** added LRD's worst state to HD DATA's frame decoder. Counted together, with everything the ordinary chain does, the peak is higher, 39 to 60 % anchored, and the mean lower, 16 to 21 %. The 41 % is replaced by these.

## What each strategy costs in reception

| | A | B | C |
|---|---|---|---|
| Threshold, steady channel, 250 paired bursts a level | reference | **0.26 dB worse** (0.16 to 0.37) | the same without HD DATA |
| Share of the time the full search runs on noise | 100 % | 48 % | 100 % |
| HD DATA burst over the front of an LRD message, 60 runs, 24 and 35 dB-Hz | 68 and 82 % read | 72 and 87 % | 82 and 83 % |
| … in the data, up to 1.7 s | all read | all read | all read |
| … in the data, 2.5 to 3.5 s | **23 and 8 %** | 32 and 8 % | **0 and 0 %** |
| … over the end | all read | all read | all read, up to 0.26 s later |
| Ordinary receiver's output, bit for bit | unchanged | unchanged | unchanged |

HD DATA at 55 dB-Hz in all of these. Where LRD is stronger than HD DATA (65 dB-Hz) all three read everything. Differences of a few percent between columns are chance: 60 runs. Source: [beside.csv](../results/beside.csv), [staged_sense.csv](../results/staged_sense.csv).

C loses the long bursts because phase 3 gives a message up after 2 s without samples. A sees samples full of HD DATA and mostly fails too.

**Response time.** Without interference a message is out 0.27 s after its last tone in all three. With C and a burst over the end it took up to 0.52 s. The answer must begin 0.55 s after the burst, so 26 ms were left. A burst that goes on longer costs the answer; the message is still read.

## Recommendation, for S7 to decide

1. **Measure A first.** It is the simplest, and only its numbers tell whether B or C is needed.
2. **C, in reserve,** if the mean during HD DATA is too high. It costs 32 bytes and little reception.
3. **B, last.** It is the only one that helps on noise, where a radio spends its time, and it costs 0.26 dB. It does nothing for the longest block. It exists only in the test build ([`native/joint.py`](../native/joint.py)).
4. **Reword the gate.** "Finder and modem under 30 % in the busiest half" fails by this estimate before LRD is added. Two limits would say what is meant: a mean, and no two neighbouring blocks longer than the 64 ms of the ring. The number is S7's to set.

## A risk nobody had on the list: M17 voice

While M17 voice is heard, Codec 2 takes 14.7 ms of every 20 ms on average and 18.7 ms at the peak. That is a measurement on a DM-32UV by the codec's authors, interruptions included, quoted in the project's `CODEC2_FIRMWARE_STUDY.md`. LRD's search would take about 2.7 ms more out of a block (anchored). 18.7 and 2.7 are more than 20, so **a single speech frame may come late, and clicks are possible**. Whether the audio buffer hides that was not examined. The simulation here has no speech decoder in it.

A way out is C's rule widened: rest while speech is being decoded, too. The channel is occupied then anyway. **Proposed, not built.**
