<!-- SPDX-License-Identifier: MIT -->
# Phase 22B known issues

| ID | Issue | Impact | Status / next step | Evidence |
|---|---|---|---|---|
| KI-22B-1 | Phase 22A says it "re-checked 3200 encoder equality" (CODEC_AUDIT §1). Measured here: c2fx's encoder frames equal the reference encoder's on 61.4 % (3200) and 49.7 % (1600) of frames after a one-frame shift, 0 % unshifted. c2fx's own vectors pass; decoding is interoperable | Wording only; the radio is not affected | IR-22B-6 (docs owner corrects the sentence) | HOST, `results/codec1600.json` |
| KI-22B-2 | The fixed-point 1600 decoder produces a start-up transient: first 40 ms on silence peak at −30.7 dBFS (reference −49.6) | An audible click at the start of each take / over | IR-22B-3 (fade-in or priming, firmware audio session) | HOST |
| KI-22B-3 | The existing limiter ceiling (28000) lets shouted speech drive the fixed-point decoders to full scale (KI-22A-7 under the real chain): 119 / 127 full-scale samples in 4 s of shouting | Distortion on loud voices | Candidate: ceiling 16000 (LIMITER_COMPARISON §3), IR-22B-2; listening on hardware H-22B-5 | HOST, SYNTHETIC |
| KI-22B-4 | c2fx's generated table header says the MIT grant was "not yet requested", its NOTICE says it was requested on 30 Nov 2026 | Confusing provenance record | Suggest an upstream header fix (IR-22B-5); this repository does not edit c2fx | primary source |
| KI-22B-5 | No firmware integration: the diagnostic is a tested C candidate, not linked into any profile, and no overlay 1000–1009 exists | No Audio Test on the radio yet | IR-22B-1 | design decision |
| KI-22B-6 | The radio screens are host renders; nothing was shown on a radio display | Pixel-level differences possible (anti-aliasing, colours) | H-22B-6 | SIMULATION |
| KI-22B-7 | No Hebrew speech was recorded or rated in this phase; the listening test was run only with SYNTHETIC items by an automated browser (to test the page, not the audio) | No listening verdict yet | Owner records and listens (HEBREW_LISTENING_TEST.md) | – |
| KI-22B-8 | CI cannot run the font-dependent renders or the C reference chain (no RadioFoundry tree on the runner); the tests check the documented fallback and the committed golden values instead | Font rendering is verified only where the tree was fetched | Optional CI step `fetch_rf_reference.sh` (IR-22B-4) | HOST |
| KI-22B-9 | The renderer's bidi is simplified (runs of Latin/digits kept together, Hebrew runs reversed). Mixed lines with brackets around Hebrew can come out mirrored differently from a full UAX #9 implementation | Cosmetic on rare strings | Keep UI strings simple; the radio's own Hebrew renderer decides on the radio | SIMULATION |
| KI-22B-10 | No C-SKY timing: sizes and stack are from the cross-compiler; execution time per block on the CK803S is unknown | Unknown CPU headroom during a take (expected equal to a call) | H-22B-4 | CSKY-BUILD |
| KI-22B-11 | The simulator page needs a browser that plays an 8 kHz `AudioBuffer`; verified with Chromium only (as KI-22A-14) | Playback may be silent in other browsers | document | SIMULATION |
| KI-22B-12 | The listening test's blinding is at the page level: `manifest.js` holds the key | A listener who opens it is no longer blind | Stated in the guide | – |
