# The proposed waveform and exchange, LRD-M and LRD-L

A research proposal, tested in simulation. Not firmware, not frozen.

## Exchange

```
sender     |<------------ burst, 24 to 26 s ------------>|            |  listens 3 to 5 s  | confirmed / not confirmed
receiver      finds, follows, collects soft values        | decode 0.3 | key-up 0.25 | answer |
```

* **One try fills the 30 s.** Two tries of half the length need 0.8 to 1.2 dB more, because each repeats the front and leaves room for an answer. They pay only
  when the signal is stronger: then the first try is enough and the sender knows after 15 s.
* Three facts, never mixed: *delivered* (the receiver has it), *confirmed* (the sender heard the answer), *not confirmed* (the sender does not know).
* The receiver remembers pair and number: a repeat is answered again and shown once.
* An answer outside its window (±80 ms on the sender's own clock) does not count.

## LRD-M burst

| Part | 60 ms tones | Purpose |
|---|---|---|
| Front | 40 to 96 tones: one 8-tone word repeated, the last word names the format | time, carrier, format |
| Data | about 280 to 350 tones, 2 coded bits each | tail-biting K = 9 code, mother rate 1/3 (generators 557, 663, 711 octal), golden-ratio interleaver, Gray mapping |
| Tag, in the middle and at the end | 2 x 16 tones, one of 1024 sequences | 256 message tags x 4 versions of redundancy |

* Tones: ±100 Hz and ±33.3 Hz, exactly what repeated dibits give at D = 100 Hz. Spacing 66.7 Hz, so 15, 30, 45 and 60 ms tones are orthogonal.
  About 230 Hz are occupied; the receiver's noise bandwidth per tone is 1/T = 16.7 Hz.
* Formats: 96, 176, 288, 448 information bits (60 ms) and those plus 576 (30 ms), CRC-24 included.
* **Who sent it** is not transmitted: the CRC is combined with the pair's number, and the receiver tries the numbers it knows.
* **Adding soft values of two bursts** needs the same format, the same message tag, a carrier within ±100 Hz and less than 40 s between them, and the new burst is
  always tried alone first. Two different messages could only meet if two senders used the same format within 40 s on the same carrier with the same tag of 256; then
  the CRC refuses the sum.

## Receiver

1. Undo a known high-pass if there is one; add the frequency samples up to a phase; form exp(j·phase). This is the hard-limited signal, whole clicks included.
2. Finder: tone energies 3 times per tone on a carrier grid of 1/(1.5 T); log-likelihood ratios of the repeated word; for each start phase and carrier one 8-bit sum that never
   goes below zero (CUSUM). Opens at 16 nats.
3. Closing word: end of the front and format. Then a hidden Markov model follows the carrier, causally, 33 numbers of state.
4. Soft bits (ln I0), 8 bits each. Viterbi, CRC, known pair numbers.

**False events.** For any input that does not contain the word, each sum passes 16 nats less often than once in e^16 steps; a wrong text needs the 24-bit CRC to agree by
chance: at most 2^-24 per decoding and known pair. Measured: `results/false.csv`.

## Answer

64 to 80 tones of 60 ms (96 to 128 of 30 ms), a sequence made from pair, number and verdict. Only the sender of that message can expect it. The sender tests one
sequence with a likelihood ratio; the probability of a false confirmation is at most 1e-7 per listening window, whatever is on the air that does not know the sequence.

## LRD-L, the fallback

±2 kHz two-level chips, 1200 per second. Every coded bit is a balanced word of 20 chips, sent upright or inverted (448 bits); front 1536 chips, tags 2 x 512, answer 3072.
Detected on the frequency samples as they are, clicks clipped at ±3.5 kHz. If the ±1.7 kHz filter may act: ±1.4 kHz chips (0.7 dB less with the wide filter). It needs no response at 0 Hz, no exact scale and no search for the carrier.

## Choosing the mode

1. FP3.1 while the last level heard from the peer is above about 47 dB-Hz: seconds instead of half a minute.
2. LRD-M in two tries (30 ms tones) at 23 dB-Hz or more, when the level is known and fresh.
3. LRD-M in one try otherwise: 30 ms tones as the rule, 60 ms tones when standing still with a radio known to be stable (positions gain 3 dB).
4. LRD-L in a fast vehicle (above roughly 50 km/h on UHF), where LRD-M stops at 77 %, and wherever LRD-M is known not to work on the hardware.

By hand: *normal*, *long range*, *long range, standing*, *long range, driving*. The receiver needs no setting inside one tone length; listening for both lengths at once needs trimmed radios (memory).

## Payload

* Position, 72 bits: kind 2, urgent 1, number 5, latitude 24, longitude 25 (both 1.2 m steps), altitude 9 (10 m), battery 3, fix age 3. No fix gives no coordinates; a typed-in
  position is marked. The option without the high parts of the coordinates (55 bits) needs a known place within 39 km.
* Text: a static model of Hebrew and English (order 2, 31 KB) with a range coder; any Unicode string survives; what does not fit is refused, never cut.
