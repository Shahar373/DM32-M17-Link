# Third-party notices

Binary packages built from this repository may contain or load the following. Include this file with them.

## OnAir plugin SDK header (CC0-1.0)
`plugins/onair/sdk/onair_plugin.h` from OnAir (https://github.com/adswill/OnAir), unchanged.
- sha256 `88ca92640144c55370c51080c0165aea766657f5541baf9efdb060c9b4077c0d`.
- Dedicated to the public domain under CC0-1.0 by its authors.
- "OnAir" and "OnAir SDR" are names of that project. This plugin works with OnAir SDR and is not affiliated with it.

## Codec 2 (LGPL-2.1)
https://github.com/drowe67/codec2 at c7d739e5d3b1f3dd90a5324c20e016715c204865.
- Copyright David Rowe and contributors.
- Loaded at run time as a separate shared library; never linked into M17Link's code, and replaceable by the user.
- The Windows package and the OnAir plugin package bundle `libcodec2.dll`, built unmodified from that commit by
  `tools/scripts/build_codec2_windows.sh`, with the licence (`COPYING`, LGPL-2.1) and the complete source of that
  commit (`third_party/codec2/codec2-<sha>-source.tar.gz`), as LGPL-2.1 section 6 requires.

## M17 conformance vectors (CC0-1.0) and harness (MIT)
https://github.com/M17-Project/m17-conformance at f11283b. Used for testing only.

## RadioFoundry (MIT): firmware images only
https://github.com/RadioFoundry/RadioFoundry, and the PR 1593 branch at 56417e3e.
- Copyright The RadioFoundry Authors.
- MIT License; see `LICENSE` and `AUTHORS` in that tree.
- Firmware images also contain FreeRTOS (MIT) and newlib (BSD), as listed in RadioFoundry's
  `platform/hrc7000/THIRD_PARTY`, and c2fx (MIT, with Codec 2-derived tables; see docs/LICENSES.md).

## Liberation Mono Bold 2.1 (OFL-1.1): Hebrew glyphs in firmware images
The radio's Hebrew letters (`firmware/rf_tree/core/ui/m17h_font_data.inc`, overlay 0200, `CONFIG_M17LINK_HEBREW`) are
bitmaps rasterized by `tools/radio_ui/hebfont.py` from Liberation Mono Bold 2.1.
- Digitized data copyright (c) 2010 Google Corporation, with Reserved Font Arimo, Tinos and Cousine.
- Copyright (c) 2012 Red Hat, Inc., with Reserved Font Name Liberation.
- SIL Open Font License 1.1. The full license text is in the generated file's header. The bitmap face is a
  derivative and is not called Liberation. The code that draws it is MIT.

## FLEURS speech (CC BY 4.0): audio research only
`research/fp21-audio-quality/listening/audio/` holds processed speech from Google's FLEURS dataset; source, licence and changes are in
`research/fp21-audio-quality/listening/ATTRIBUTION.md`. It is in no firmware image, package or release.

## M17 specification
The M17 Project's specification, version 2.2.0, was the reference for the implementation.
