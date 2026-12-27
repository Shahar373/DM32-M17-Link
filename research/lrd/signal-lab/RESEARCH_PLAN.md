# Research plan

**Question.** How far down can a 100-character Hebrew message or a position go, and still be confirmed to the sender within 30 seconds, on two DM-32UV as they
are, without more power, another antenna or a hardware change?

**Rules.** Everything is measured in C/N0 (dB-Hz) at the receiver, so a gain is a gain in energy and not in definition. Today's link is measured on the
same chain, twice: as it is, and when it may use the same 30 s. The receiver is told nothing (time, carrier, format, level, message number); a run with
hidden knowledge is called an oracle and appears only as a bound. A count comes with its 95 % interval. The final numbers use seeds that nothing else used.

| Phase | Question | Where |
|---|---|---|
| A Numbers | Are Eb/N0, Es/N0, C/N0, bandwidth and the bounds right? | `tests/test_units.py`, `tests/test_radio.py`, e0, e7, `reference-s5` |
| B Modulation | Which rate, tones and deviation? What do the DM32's samples still hold below the FM threshold? | e1, e2, e6, e13, `experiments/independent/` |
| C Receiver | What does the radio's path cost, and what breaks it? | e5, e10 |
| D Coding | Which code at which rate, at what price in memory? | e4, e13 |
| E Delivery | One long burst or several? How long an answer? What if it is lost? | e8, `tests/test_exchange.py` |
| F Payload | How few bits hold the text and the position? | e3, `tests/test_packet.py` |
| G Channels | Steady, fading, drift, interference | e8, e10 |
| Final | The frozen proposal, in the memory a radio has | e12, e14 |

**How decisions were taken.** Screen by ideal soft bits (cheap), keep what the radio can send, then burst by burst blind, then whole exchanges, then
validation. An idea was dropped when it lost at one stage and nothing later could win it back; [RESULTS.md](RESULTS.md) lists each with its reason.

**Not studied.** Voice; choosing frequencies; range in kilometres (it needs a propagation model and antennas; dB are given instead).
