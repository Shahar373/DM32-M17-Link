<!-- SPDX-License-Identifier: MIT -->
# The smallest thing worth building

## Modes: normal, and one long-range waveform

| Candidate set | Verdict |
|---|---|
| Normal M17Link | stays as it is, always first |
| **50 symbols/s, 20 ms tones, K = 9 rate 1/3** | **the only long-range waveform to build** |
| LRD-M with 30 or 60 ms tones | not beside it: at best 1 dB more when standing still, and it fails in a vehicle. 60 ms tones also need a larger finder than fits |
| 80 symbols/s | no: 1.4 dB less, gains nothing but time that nobody lacks |
| LRD-L (1.4 kHz tones) | **kept on paper as the fallback.** Built only if recordings show that the discriminator cannot carry the narrow one: [criteria](HARDWARE_UNCERTAINTY.md#when-to-fall-back-to-lrd-l) |

Two long-range waveforms in one image would need two finders running side by side, twice the search load, and a choice on the screen that the operator cannot make well. A fallback **replaces** the 50-symbol/s mode, it does not join it.

One waveform carries three burst lengths. The receiver tells them apart by the closing word in front of the data; nobody chooses them.

| Content | Information bits | Tones | Burst | With answer |
|---|---:|---:|---:|---:|
| Position, short telemetry | 96 | 440 | 11.4 s | 15 s |
| Longer telemetry, very short text | 176 | 690 | 16.4 s | 20 s |
| Text, about 75 to 100 Hebrew characters | 448 | 1040 | 23.4 s | 27 s |

**Why 27 s and not 30:** a 30 s burst leaves no room for the ordinary attempt that comes first. The shorter one costs 0.3 dB and leaves 3 s.

## The exchange

```
send ─► NORMAL ── receipt ───────────────────────────────► CONFIRMED
           │ no receipt within 2.9 s, and burst + answer still fit
           ▼
        BURST ─► WAIT 3.5 s ── answer to this message ───► CONFIRMED
           │         └──────── nothing ──────────────────► UNKNOWN
           └── operator's key, transmit lock, error ─────► UNKNOWN
```

| State | What the operator may be told |
|---|---|
| CONFIRMED | "Received." The other radio answered exactly this message |
| DELIVERED | only at the receiver: a message is there |
| UNKNOWN | "Sent. Not confirmed." Something was on the air; it may have arrived |
| NOT_SENT | "Not sent." The transmitter never took a tone. If the ordinary try was interrupted it says UNKNOWN: only the ordinary code knows |

* The receiver answers a repeat again but shows it once. The last 8 messages are remembered by pair, number **and checksum of the content**, whichever way they came. A radio that was switched off and counts from the start again therefore loses nothing.
* One message at a time. A second one is refused until the first has its result, and never takes its place.
* If the number of a message cannot be read for sure, the message is shown and **not** answered. A missing confirmation is honest; a wrong one is not.
* Every way out ends in one place that switches the carrier off and restores the ordinary settings.
* The deadline is checked in every state and survives the wrap of the clock.

## Buffers and tasks

```
interrupt ─ samples ─► dmr task: ordinary modem ─► LRD receiver ─ "said" ─► radio task: transaction, answers, notes
                       dmr task: transmitter    ◄─ LRD tones    ◄─ "out"  ─┘
```

* The receiver belongs to the `dmr` task alone, the transaction to the `radio` task alone. Between them stand single bytes, written last.
* One block, `max(finder, soft bits + max(tracker, decoder), answer) + fixed part + sender`: **3,332 B in the preferred layout** (3,188 receiver, 144 sender), of its own. HD DATA's memory is not used.
* The ordinary modem goes on hearing everything. LRD only reads the samples behind it.

## Screen

Send a message or a position. That is all. While the long-range attempt runs the screen shows one line, "Long range, 18 s", and the key cancels it. **Never on any screen:** symbol length, deviation, code rate, receiver choice, register values. One setting is enough: "Long range when needed: on / off".
