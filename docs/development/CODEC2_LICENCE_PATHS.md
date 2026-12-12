# Codec 2 on the radio: licence paths (Phase 5B)

**This is an engineering record, not legal advice.** It lists, file by file, where the code and data that the
experimental native-codec firmware links come from, and the paths to an image that could be distributed. The operator
decides, with legal advice where needed. Until then **no image containing c2fx or c2x1600 is published** (the release
workflow ships only `daily-rx-only-novoice`, which the build proves links no codec), and `install_ready` stays false.
Background: [CODEC2_NATIVE_RESEARCH.md](CODEC2_NATIVE_RESEARCH.md) section 3, [LICENSES.md](../LICENSES.md).

## 1. What `m17link-experimental` links, by origin

| Component | Files | Origin | Licence | Status |
|---|---|---|---|---|
| c2fx kernels (synthesis, analysis, FFT, fixed-point maths) | RadioFoundry submodule, pinned | c2fx | MIT | clear |
| c2fx 3200 quantiser tables | `c2_3200_tab.c` (c2fx) | values from Codec 2's codebook files | **unresolved**: MIT grant requested upstream, unanswered | blocks publication |
| c2x1600 (1600 bit layout, dequantiser, interpolation, encoder rows) | `research/codec2/c2x1600/c2x1600.[ch]` → `m17link_codec/` | written for this project on c2fx's API; Codec 2 read for the bit layout and decoding rules, not copied | MIT (ours) | open question: are rules learned from LGPL code free interoperability facts? |
| 1600 LSP quantiser | ten `{first, step, bits}` grids in `c2x1600.c` | formulas equivalent to Codec 2's 1600 codebook files | MIT (ours) | **formulas do not by themselves settle the question** (see 2) |
| Phase 5B envelope | `c2x1600_env.[ch]` | copy of c2fx's `c2fx_envelope.c`, changed (paired DFT) | MIT (c2fx's notice kept) | clear |
| Phase 5B cosine table | `cos512[]` in `c2x1600_env.c` | `round(cos(2πn/512)·2^30)`: computed, a mathematical constant | MIT (ours) | clear |
| M17Link overlays 0001–0005, TX guard | `firmware/overlays/`, `firmware/rf_tree/` | ours | MIT | clear |
| RadioFoundry, FreeRTOS, newlib | fetched | — | MIT / MIT / BSD | clear |
| AMBE+2 | never in the repository or our artifacts | user's stock firmware, merged at install | proprietary | not ours to ship; untouched |

## 2. Why formulas are not automatically enough

Rewriting a table as `first + step × index` removes the copied *file*, but the numbers are the same numbers. If those
numbers are protectable expression (rather than facts needed for interoperability with the M17 bit-stream), a formula
that regenerates them may still be covered. The engineering position is that a uniform quantiser grid defined by the
M17/Codec 2 bit-stream is an interoperability fact; that position has not been tested by anyone with standing.

## 3. Paths to a distributable image

| Path | What has to happen | Result for the image | Cost |
|---|---|---|---|
| **A. Upstream grant** | c2fx's maintainers (or Codec 2's authors for the table values) confirm MIT for the 3200 tables; operator accepts the formula position for 1600 | all MIT; notices only | waiting on third parties |
| **B. Formula 3200 + formula 1600** | replace `c2_3200_tab.c` with its two formulas (best proposed to c2fx upstream); operator accepts the interoperability-fact position, with advice | all MIT, if the position holds | small code change; a legal judgement |
| **C. Treat as LGPL-2.1** | ship the image with LGPL §6 relinking material: object files or the full source (already public), build instructions, notices, a source offer | MIT + LGPL obligations; distributable | documentation and packaging work; no code change |
| **D. Host-assisted only** | keep the codec on the PC (Codec 2 loaded at run time, replaceable) | the radio image carries no codec (today's release) | none: this is the shipped mode |

Path D stays available whatever is decided. Path C is the safe fallback if A and B stall: all firmware source is
public, so §6 is satisfiable, but the obligation must be documented *with* the image, in the release package.

## 4. Rules the repository enforces

- CI's firmware job builds only the RX-only profiles; the release job packages only `daily-rx-only-novoice`, and
  `build_profiles.sh` fails that profile if its linker map contains c2fx ("no c2fx in the image (linker map)").
- For `m17link-experimental`, `build_profiles.sh` checks that the 1600 decoder and encoder (including
  `c2x1600_envelope`) are linked, so a silent drop of the codec is caught.
- Experimental and RX+TX images are built for local verification only; their `.bin` files are not committed or
  attached to releases.
- Only research sources we wrote, or MIT files with their notices, are committed. Reference Codec 2 is fetched into
  `research/codec2/_work` (git-ignored) for comparison and is never linked into firmware.
