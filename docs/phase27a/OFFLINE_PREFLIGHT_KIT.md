# RC1 offline preflight kit

`M17Link-RC1-Offline-Preflight-Kit.zip` lets the owner run the offline preflight for the frozen RC1 image on Windows
without rebuilding it. It is private and is not a release. It contains no firmware image, no codec bytes and no
flashing or serial tool. Generator: [`tools/phase27a/make_preflight_kit.py`](../../tools/phase27a/make_preflight_kit.py).
Runner and launchers: [`tools/phase27a/preflight_kit/`](../../tools/phase27a/preflight_kit/). Hebrew guide:
[`README_HE.md`](../../tools/phase27a/preflight_kit/README_HE.md).

## What is in it, and from where

| Kit path | Source |
|---|---|
| `firmware/rfoundry_dm32.map`, `flags`, `build_info`, `version` | The build folder whose image is the RC1 image (`9cccd8fc…`, 697,356 B). This is the kit build in [final_build_1579c0ed48ab_kit_check.json](data/final_build_1579c0ed48ab_kit_check.json). The map's `__image_end` gives exactly 697,356 B. |
| `reference/lean/…`, `reference/pf-m17link-lean.json` | m17link-lean built at `1579c0e` with the same build identity (`02e40e29…`). The develop CI run at `1579c0e` (run 49915229285, job `firmware`) built the same SHA-256. |
| `reference/pf-m17link-preview.json` | The preflight (`--rxtx --release-only`) on the RC1 image with its map and flags |
| `m17link/…` | `m17link_preflight.py`, `check_preview_preflight.py`, the identity record and the recovery and operator documents, taken from git at `1579c0e` |
| `radiofoundry/…` | `hrc7000_codec.py` and its `rfoundry` package (board registry, public codec maps), MIT, taken from git at the pin `56417e3e` |
| `evidence/` | The final-build evidence, the kit-build record and the Lean reference |

`KIT_MANIFEST.json` lists every file with its SHA-256 and its source revision. `SHA256SUMS.txt` lists them for the
kit's own integrity check.

The generator refuses to write a kit if any of these fail:
- the image does not match the evidence;
- the version file does not carry the evidence's build identity;
- the map belongs to another image size;
- Lean was built with another identity;
- the preview does not pass `check_preview_preflight.py` against Lean;
- the pinned codec tool fails its self-test;
- an image would end up in the kit.

The map and flags of a second independent RC1 build (build 4) were compared. The flags are byte-identical. The maps
differ only in absolute work paths and the sizes of `.debug_*` sections, which are not loaded into the image.

## Two images, two stages

| Stage | Input | Checks |
|---|---|---|
| A, `app` | the application-only RC1 image | The SHA-256 and size match the evidence. Then the unmodified preflight runs with `--rxtx --release-only`, using the image and the same build's map and flags. |
| B, `merged` | the image after the stock-codec merge, made on the owner's PC from the owner's NRF 049 file | The first bytes are the verified image, followed by 0xFF up to +0xDC000. Then the full preflight runs: backups, stock file, a single calibration page at 0x0B3000, and the NRF-049 code and tables in the slot. |
| after install, `readback` | a program-flash read file | The bootloader matches the backup, and the flash from 0xC000 matches the merged image (file comparison only) |

The preflight's verdict is printed unchanged. Its one known FAIL for this Lean-based image is the network
feature list. The kit accepts that FAIL only when `check_preview_preflight.py` confirms the list equals the pinned
Lean report, which is the CI rule. Any other FAIL, or a required SKIP, fails the stage.

The merged image is expected to be 996,868 B, the same as in Phase 12.1:
- 901,120 B is the application area plus padding.
- 95,748 B is the codec slot: a 128 B header, 83,456 B of code, 12,152 B of tables, and 3 relocations from the public
  `dm32-nrf-049` codec map.

The test computes this size. It has not been measured on a real merge, which needs the owner's stock file.

## Tests

- `tests/preview/test_rc1_preflight_kit.py` (SYNTHETIC fixtures in `tests/preview/rc1_kit_fixtures.py`) covers the
  generator's refusals, the kit integrity check, stage A, and that a broken TX guard proof or any other FAIL is not
  excused. It also covers stage B, which is NO-GO on synthetic codec bytes; the readback comparison; and the pinned
  tool's merge layout.
- On Windows, the `windows-labs` CI job builds a synthetic kit and runs `1_VERIFY_KIT.bat` and
  `2_PREFLIGHT_APP_ONLY.bat` from a path with a space and Hebrew letters, without `PYTHONUTF8`.
