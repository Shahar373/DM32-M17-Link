# Licenses

**This repository:** MIT ([LICENSE](../LICENSE)). Every source file we wrote carries `SPDX-License-Identifier: MIT`.

| Part | License | How it relates to the rest |
|---|---|---|
| M17Link Core, KISS, TNC, SDK, Studio, CPS, adapters, tools, docs | MIT | Clean-room from the M17 specification |
| `plugins/onair/sdk/onair_plugin.h` | CC0-1.0 (OnAir SDK carve-out) | Vendored verbatim; the plugin is MIT |
| `upstream/m17-conformance` (submodule) | MIT code, CC0 vectors | Test only |
| Codec 2 (built by `tools/scripts/build_codec2.sh`) | LGPL-2.1 | **Not linked.** Loaded at run time with `dlopen`/`LoadLibrary`, so users can replace it. Distribute its source/offer and license with any binary package that includes it |
| PySide6 / Qt 6 (Studio dependency, not shipped here) | LGPL-3.0 | Dynamically linked Python modules |
| numpy, Pillow, pyserial (dependencies, not shipped) | BSD-3 / HPND / BSD-3 | |
| RadioFoundry (fetched at build time, not in this repository) | MIT | Firmware base. Our overlays are MIT |
| c2fx (fetched as a RadioFoundry submodule) | MIT, with an open question | Its quantizer tables come from Codec 2 (LGPL-2.1); an MIT grant was requested upstream and is unanswered. It is linked into every image with on-radio M17 voice (`CONFIG_M17_VOICE=y`: `daily`, `daily-rx-only`, the `m17-*` profiles); `CONFIG_M17_STATIC_CODEC=n` only drops the encoder. `daily-rx-only-novoice` links no c2fx (the build checks its linker map) |
| MBE 2400 / IMBE 4400 (`tools/audio-lab/fp21`, research) | MIT, with ISC tables from mbelib, in RadioFoundry | Built on the researcher's computer from the pinned RadioFoundry; nothing is committed. **Not in any firmware image or in the Gateway.** Patents were not reviewed |
| FLEURS speech (`research/fp21-audio-quality/listening`) | CC BY 4.0 | Processed clips for a listening test; attributed there; in no package |
| pystoi, pyrnnoise, faster-whisper, pycodec2 (audio research, not shipped) | MIT, not stated on PyPI, MIT, BSD | Optional tools of `tools/audio-lab/fp21` and `research/fp21-audio-quality` only; check the installed version's licence before any other use |
| FreeRTOS, newlib (in firmware images) | MIT, BSD | |
| AMBE+2 (DMR vocoder on the DM32) | Proprietary | **Never in this repository.** RadioFoundry merges it from the user's own stock firmware file at install time |
| C-SKY GCC toolchain | GPL-3 (tool) | Build tool only; outputs are not affected |
| M17 specification | GFDL / CC (document) | Used as a reference; no text copied beyond constants |

## GPL code deliberately not used
These are GPL/AGPL M17 implementations: libm17 and M17_Implementations (GPL-2), m17-tools, gr-m17, m17-fme and
m17-cxx-demod (GPL-3), and pyM17 (AGPL).
- No code was copied from any of them.
- The cross-check against SP5WWP's tools ([CROSSCHECK.md](development/CROSSCHECK.md)) builds them in a scratch
  directory outside this repository and runs them as separate programs that exchange files and pipes. That does not
  create a derivative work, and nothing of theirs is shipped.
- OnAir's native M17 decoder (GPL-3) was not read for implementation.

See [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) for notices that must travel with binaries.
