<!-- SPDX-License-Identifier: MIT -->
# Hardware validation plan

For the owner. **Session S5 ran none of it.** Any transmission needs a licence, a permitted frequency and the project's TX rules. Each step stops the next if it fails.

| Step | What | RF | Passes if |
|---|---|---|---|
| 0 | [Word test](HEBREW_WORD_TEST_V2.md), codecs only, on a computer | no | MBE 2400 keeps at least 80 % of HD's word score |
| 1 | Licence and patent check of MBE 2400 (it is compatible with D-STAR's voice frames) and of the `c2fx` tables | no | written answer |
| 2 | Time on the DM32, transmitter inhibited: both decoders, MBE encode, stack high-water | no | worst case under 70 % of the frame time; stack floors kept |
| 3 | Receive only, 24 h on a busy channel and 24 h on an empty one | receive | no false opening on noise; on M17 traffic no more than standard M17 has |
| 4 | Cable and attenuators, 60 dB minimum, both radios: frames right against level in 1 dB steps, for HD, Standard and long range | cable | long range at least 1.3 dB better than HD at 90 % |
| 5 | As 4, two-level emission on an analyser | cable | deviation and mask as four-level |
| 6 | As 4, 200 late entries a mode; one radio rebooted; an FP3 radio as peer | cable | AR-4 and AR-5; no lock-up |
| 7 | Position and text at 2, 4 and 6 dB below the voice limit | cable | delivery at 4 dB below at least 90 %; nothing wrong accepted |
| 8 | Field, fixed points at rising distance; the two modes in alternating, randomised order; position noted by hand | air | word score with intervals per point |
| 9 | Log C/N0 at **both** ends in step 8 | air | gives the asymmetry and its speed |

Step 9 decides whether adaptation deserves another look: only if the median difference between the directions is at least 4 dB and lasts over several turns.

Field record for step 8: date, place, height, antenna, power, band, noise at both ends, firmware hashes. Report the longest distance with its word score, never alone.
10 to 20 km is a target, and at hand height the horizon may end the link before the coding does.
