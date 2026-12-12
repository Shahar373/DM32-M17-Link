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
| c2fx (fetched as a RadioFoundry submodule) | MIT, with an open question | Its quantizer tables come from Codec 2 (LGPL-2.1); an MIT grant was requested upstream and is unanswered. This affects firmware images built with `CONFIG_M17_STATIC_CODEC=y` |
| FreeRTOS, newlib (in firmware images) | MIT, BSD | |
| AMBE+2 (DMR vocoder on the DM32) | Proprietary | **Never in this repository.** RadioFoundry merges it from the user's own stock firmware file at install time |
| C-SKY GCC toolchain | GPL-3 (tool) | Build tool only; outputs are not affected |
| M17 specification | GFDL / CC (document) | Used as a reference; no text copied beyond constants |

## GPL code deliberately not used
These are GPL/AGPL M17 implementations: libm17 and M17_Implementations (GPL-2), m17-tools, gr-m17, m17-fme and
m17-cxx-demod (GPL-3), and pyM17 (AGPL).
- No code was copied from any of them.
- A future cross-check with m17-cxx-demod will run it as a separate program, which does not create a derivative
  work.
- OnAir's native M17 decoder (GPL-3) was not read for implementation.

See [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) for notices that must travel with binaries.
