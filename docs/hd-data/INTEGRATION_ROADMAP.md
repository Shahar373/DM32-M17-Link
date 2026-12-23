<!-- SPDX-License-Identifier: MIT -->
# HD DATA integration roadmap

Each stage has a gate. A failed gate stops the stages after it. This branch ends before S1.

## Software, no radio needed

| Stage | Work | Gate |
|---|---|---|
| S1 | Review; merge into `develop` (owner's decision) | CI green; Gateway unchanged with HD DATA off |
| S2 | Gateway web page and Hebrew texts for the existing API; the event `hddata.update` is already sent | an operator can tell DELIVERED, UNKNOWN and INTERRUPTED apart without help |
| S3 | Put the service behind the Gateway's transmit scheduler, instead of only the gate, so that it takes turns with M17 traffic and beacons | no M17 message waits longer than one HD burst (3.8 s) |
| S4 | Automatic choice of rate from the share of lost frames | not slower than the best fixed rate by more than 10 % in the benchmark |
| S5 | Measure the limiter on soft values for M17 decoding too; keep it for both if it helps | same method as `soft_bits.py` |
| S6 | Pack and size a deployment; measure CPU on a Raspberry Pi 5 | under 10 % of one core while receiving |

S3 matters most: today the simulated HD station shares the Gateway's transmit *permission and budget*, not its queue.

## Radio, receive only

The research's [validation plan](../../research/m17link-hd-voice-data/HARDWARE_VALIDATION_PLAN.md) has the detailed steps. **Every stage needs the operator and separate approval.**

| Stage | Work | Gate |
|---|---|---|
| H1 | An SDR receives a **cabled**, attenuated HD test signal from a signal generator; decode with `wire.py` | loss within 2 dB of the simulation |
| H2 | Experimental firmware with only HELLO, RX_ENABLE, RX_FRAME, RX_END. **No transmit code in it.** Port 3 and a capability bit agreed first | stack gate and memory budget pass; no lost bytes at 115,200 baud; normal M17 reception unchanged |
| H3 | DM32 soft values against the same signal; measure sync loss, levels, time per frame | frame loss within 2 dB of the SDR |

## Radio, transmitting

Only after H1 to H3, a legal check that the emission is allowed where it is used, and the operator's explicit approval.

| Stage | Work | Gate |
|---|---|---|
| T1 | HDRAW transmit half in firmware, through the **existing** arm request, limits and time-out timer | every refusal rule tested on a host build; pulling the cable during an upload never keys |
| T2 | Into a dummy load: deviation, occupied bandwidth, turnaround | mask kept; turnaround measured and put into the ARQ timing |
| T3 | Two radios, cabled and attenuated | same delivery states as in simulation; no false DELIVERED |
| T4 | On air | operator's decision |

`HOST_RADIO_TX_ENABLED` changes in a reviewed commit at T2, not before.

## Handheld without a computer

Starts after H3. Text and position: [open points](HANDHELD_TEXT_POSITION.md#what-is-missing-before-anyone-can-decide), above all the automatic answer. Stored voice: [no-go](HANDHELD_VOICE_STORAGE.md).

## Decisions that are not technical

| Question | Who |
|---|---|
| HD frames are not M17. Should this project have a mode of its own? | owner, M17 community |
| IMBE patents and licence | legal review |
| KISS port 3 and capability bit 16 | owner, RadioFoundry |
| Is the emission allowed, and where? | operator |
