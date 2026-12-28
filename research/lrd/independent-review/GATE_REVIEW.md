# Comments on S7's proposed gates

About `docs/fp31/lrd/PLAN.md` at `b39083d` on `integration/field-preview-3.1`, read after the review was finished. S7 asked for objections before any measurement. Advice only.

| Gate | Opinion |
|---|---|
| **G0** review | Reproduction within 1 dB: **met** for FP3.1 (own code) and for the discriminator claim (own code). S2's receiver was rerun with new seeds and lies above own bounds; it was not rewritten. "No open objection of high rank": **not met**. F-03 (tone spacing) and F-05 (100 characters) are open and need no radio. F-01 and F-02 can only be closed by G2, so they should not block it |
| G0, choice of waveform | **LRD-M with 30 ms tones, K = 9**, spacing estimated by the receiver, received 500 Hz off tune until F-07 is settled; **LRD-L at 1.4 kHz developed beside it**. Not S1's 80/s: its margin against a high-pass is matched by S2's 15 ms tones |
| **G2** level | **Object.** 25 dB-Hz needs an attenuator chain nobody has. Use 35 to 40 dB-Hz, never above 44: at 50 a bad detector looks sound |
| **G2** criterion | **Object** to "discriminator limit costs below 1 dB": it asks only about saturation. Sine, XOR and product detectors do not saturate and fail (F-02). Use the rebuilt line's width: under 1 Hz passes, 2 Hz or more fails, with the line heights of [VALIDATION_PLAN.md](VALIDATION_PLAN.md) |
| G2, to add | the same 0 and 500 Hz off tune; registers 0x73, 0x7E, 0x4B; both RF set-ups if the two radios differ |
| G2, scale | 5 % is right for 30 ms tones; 60 ms need 2 % |
| **G3** | Agree. Count the 1.5 to 2.5 KB for text and exchange beside the receiver's 6.5 to 7.5 KB |
| **G4** numbers | 50 messages a level: 45 of 50 means 78 to 97 % (95 %). Enough for "within 3 dB", not for "90 %" at one level; fit a curve through all five. No false confirmation in 250 only shows less than 1.2 %; the design bound carries that claim. Add Hz per step and drift of the sender, measured first |
| G4, 30 s | must be counted from "send", not from the first tone (F-06) |
| **G5** numbers | 24 h without a false message shows less than one in 8 h. "99 % recognised" needs 299 bursts without a miss, or more with some |
| **G6** | Agree, and quote the gain against FP3.1 at equal time and against S5's robust mode (F-08) |

Folder: the assignment of this session names `research/lrd/independent-review/`; `ownership.json` reserves `research/lrd/review/**`. The rule there needs the other path.
