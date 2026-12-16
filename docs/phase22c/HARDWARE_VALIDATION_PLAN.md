<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: hardware validation plan

Nothing in this phase ran on a radio. These are the checks a person with a DM-32UV, a test build
(`CONFIG_M17LINK_AUDIO_TEST=3`) and a dummy load or a monitoring receiver must run before anyone enables the feature.
They replace H-22B-1..10 for the firmware feature, and H-22B-5/9/10 carry over as H-22C-5/7/8.

| ID | Check | Pass when | Needs |
|---|---|---|---|
| H-22C-1 | **No transmission.** Enter every row, record each mode, play, cancel, press PTT while metering, recording and playing | The TX LED never lights from the Audio Test. A receiver or SDR on the channel hears nothing. PTT stops the test, and only a fresh PTT press transmits. | radio, receiver |
| H-22C-2 | **Mic route** (`dm32_mic_local`, PTB14 = 0 while not transmitting) | The meter moves with speech. FM receive audio still works after leaving. TX audio on FM and M17 is unchanged after a test (listen on a second radio). | radio, second radio |
| H-22C-3 | Refusals: start a test during a received call, during the bench test, on an FM channel, while transmitting | "The audio is busy...", "Select an M17 channel first." The test never interrupts a call. | radio |
| H-22C-4 | Stack and RAM: `m17_stack` watermarks after 10 takes of each mode and 50 enter/leave cycles | radio task free >= 680 B (static gate: 716), UI >= 600 B, audio >= 1,500 B; heap unchanged | radio |
| H-22C-5 | Real microphone levels: normal and shouted Hebrew speech ([RECORDING_SCRIPT_HE.md](RECORDING_SCRIPT_HE.md)) at gain steps 0, 5 and 10 | Readings recorded on the results form. Raw peak below clipping. Clipped output counts noted for 3200 and 1600. | radio |
| H-22C-6 | 1600 frame 0 on the air: an SDR capture of the first 80 ms of a 1600 over | Records whether the radio transmits the all-zero frame (KI-22C-3) | radio, SDR (receive only) |
| H-22C-7 | 1600 start-up click | Audible with the fix off; inaudible with it on | radio |
| H-22C-8 | Codec timing on the CK803S: `atest.codec_max_us` after 10 s takes | below 20,000 us with margin; `atest.underruns` stays 0 | radio |
| H-22C-9 | Screens on the display: every gallery state in English and Hebrew, dark and light | Text inside 240 px, RTL correct, warnings visible | radio |
| H-22C-10 | Leave, power-off, channel change during a take | No audio left playing, nothing saved, the normal receive audio works | radio |

Use only a dummy load or a receive-only SDR. Do not transmit on a real channel for these tests.
