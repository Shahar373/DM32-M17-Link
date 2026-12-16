<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: Codec 2 1600 in the Audio Test

- Codec: c2x1600 (`research/codec2/c2x1600`, the firmware's `m17link_codec`), called in 20 ms halves as the voice path
  does. 200 B/s, 10 s cap (2,008 B).
- Start-up click: the encoder's frame 0 is all zero bytes. Decoded, its LSP indices alone make a 60 ms click at
  -30.7 dBFS on silence, on every input tested (HOST, SYNTHETIC).
- The Audio Test's fix (menu "1600 start-up click fix", default **off**, so the take plays as a receiver hears it):
  frame 0 is decoded as the encoder's own silence frame `000000002575ddf2`. Frame 0 carries no input audio (the
  encoder emits the previous frame), so nothing is lost. The click drops from -30.7 to -51.1 dBFS on silence
  ([audio comparison](../development/ui-previews/phase22c/AUDIO_COMPARISON.html)).
- The fix is a playback option of the diagnostic engine only (`M17L_ADIAG_PF_NEUTRAL_FIRST`). The codec, the TX path and
  the 1600 golden vectors are unchanged.
- Not verified: whether the radio's 1600 TX path transmits this all-zero frame at the start of every over. If it
  does, other receivers click too. That needs a review of the TX path and an SDR capture (H-22C-6).
