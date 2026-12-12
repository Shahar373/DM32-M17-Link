# Pinned upstreams

Only `m17-conformance` is a submodule (its test vectors run in CI). The others are pinned by SHA and fetched by
scripts when needed. No large upstream tree is copied into this repository. Full audit:
[docs/development/UPSTREAM_AUDIT.md](../docs/development/UPSTREAM_AUDIT.md).

| Upstream | SHA | License | Used as |
|---|---|---|---|
| M17-Project/M17_spec | 02ea095 (v2.2.0) | GFDL/CC (document) | normative reference (prose, tables, formulas only) |
| M17-Project/m17-conformance | f11283b | MIT code, CC0 vectors | submodule, harness for our adapter |
| M17-Project/M17_KISS | 86e9b5d | GFDL-1.3+ | KISS port map reference |
| RadioFoundry/RadioFoundry | 606f3fe (main) | MIT | firmware base (`firmware/upstream.lock`) |
| pskillen/RadioFoundry feat/m17 (PR 1593) | 56417e3 | MIT | M17 firmware base |
| drowe67/codec2 | c7d739e | LGPL-2.1 | voice, loaded at run time (dlopen), built by `tools/scripts/build_codec2.sh` |
| OnAir | 7512830 | GPL-3 (SDK header CC0, template MIT) | plugin ABI v1 header only (`plugins/onair/sdk`) |
| M17-Project/libm17 | c749bb4 | GPL-2 | not used (read for comparison only; no code taken) |
| M17-Project/M17_Implementations | 92630c3 | GPL-2 | not used |
| M17-Project/pyM17 | d9ac339 | AGPL | not used |
| M17-Project/m17-tools | 806ec78 | GPL-3.0 | not used |
| M17-Project/gr-m17 | a6e75cc | GPL-3.0 | not used |
| lwvmobile/m17-fme | f9ed04e | GPL-3.0 | not used |
| mobilinkd/m17-cxx-demod | 9b8cec2 | GPL-3.0 | not used (planned: second independent decoder for cross-checks, run as a separate program) |
| thombles/m17rt | 3fde296 | MIT | KISS behaviour reference (no code taken) |
