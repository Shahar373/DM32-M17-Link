<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: known issues

| ID | Issue | Effect | Next step |
|---|---|---|---|
| KI-22C-1 | The DM32 mic route hook (`dm32_mic_local`, PTB14) is from the board's wiring notes, not checked on a radio | The meter may read silence, or the FM path may be affected after a test | H-22C-2 |
| KI-22C-2 | No CK803S timing: codec time is measured by the test itself only on the radio | Headroom unknown (expected equal to a call, which runs the same codec calls) | H-22C-8 |
| KI-22C-3 | 1600 frame 0 is all zero (start-up click, 60 ms at -30.7 dBFS). Whether the TX path sends it is not verified. | Receivers may click at the start of each 1600 over | H-22C-6, IR-22C-4 |
| KI-22C-4 | Codec 2 decoders overshoot to full scale on loud low-pitched speech with the production ceiling 28000 | Clicks or crackle on playback (also on a real receiver) | Limiter evidence (H-22C-5); production unchanged |
| KI-22C-5 | With the default 8 KB pool, "Original" is A-law, 1 s at most. PCM16 needs a 16 KB pool or more. | Short uncoded reference | `CONFIG_M17LINK_AUDIO_TEST_POOL` (RAM cost 1:1) |
| KI-22C-6 | A recording that PTT or a call interrupts is discarded, not kept in part | The user records again | by design |
| KI-22C-7 | With the switch off the image is about 200 B larger than the base (language tables carry the new keys, plus the build stamp). There is no code or RAM change. | none | i18n tables are per key |
| KI-22C-8 | The Python model's 1600 output is not repeatable between plays (the C engine is bit-exact and repeatable) | Python-only runs compare levels and states, not samples | as Phase 22B |
| KI-22C-9 | Host and uiSim codec times (for example "37 us") are x86-64 numbers | They say nothing about the radio | H-22C-8 |
| KI-22C-10 | Hebrew text wraps per word on the run screen, so a long translation can take two lines | none (checked in the gallery) | |
