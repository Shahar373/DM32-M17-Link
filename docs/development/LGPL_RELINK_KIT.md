# LGPL relink kit (licence path C)

**Engineering record, not legal advice.** [CODEC2_LICENCE_PATHS.md](CODEC2_LICENCE_PATHS.md) lists four paths to an
image with the native codec that could be distributed. Path C treats the codec code as LGPL-2.1 and ships, with the
image, what section 6 asks for: the means to relink the image with a modified library. This page describes the tool
that prepares that material. **Preparing it clears nothing**: no image containing c2fx or c2x1600 is published, and
`install_ready` stays false, until the operator decides (with advice).

## What the kit holds

`firmware/scripts/make_relink_kit.sh PROFILE OUTDIR` (after `build_profiles.sh PROFILE`) writes:

| Path | Content |
|---|---|
| `objects/` | every object file the image is linked from (317 for `m17link-daily`), at its build path, and the linker scripts |
| `relink.sh` | the exact link and objcopy commands make ran, with the toolchain directory as `$CSKY_GCC_DIR` |
| `rfoundry_dm32.bin`, `.map` | the image and its linker map |
| `notices/` | this repository's licence, THIRD_PARTY_NOTICES, RadioFoundry's and c2fx's licences, the licence-path record, and `LGPL-2.1.txt` when a Codec 2 checkout is found (`CODEC2_COPYING=` or `research/codec2/_work/codec2/COPYING`) |
| `README.txt` | commits, toolchain, profile variables, how to relink, the source offer |
| `SHA256SUMS` | every file above |

The script then copies the kit to a scratch directory, runs `relink.sh` and **fails unless the relinked image is
byte-identical** to the built one.

## Result (Phase 6, `m17link-daily`, container build)

```
relink kit .../relinkkit: 317 objects; relinked image identical: OK
```

About 33 MB, mostly debug information in the objects. The kit is not committed and not attached to any release.

## Using it (the recipient's side)

1. Get the source of the part to change (all public: this repository at the kit's commit, RadioFoundry at the tree
   commit; [WSL_BUILD.md](WSL_BUILD.md) gives the build).
2. Compile the changed file with the same toolchain and flags (`make` in the tree prints them; the profile variables
   are in `README.txt`).
3. Replace the object under `objects/build/m17link-<profile>/...` and run
   `CSKY_GCC_DIR=/path/to/csky-elf/bin/ ./relink.sh`.

Flashing a relinked image is the operator-approved procedure, never part of the kit.

## Limits

- The kit covers static linking as RadioFoundry does it today (no LTO in the DM32 build). If LTO were turned on, the
  objects would be GCC IR and the kit would have to say so.
- The toolchain is not in the kit; its exact version is in `README.txt` and `fetch_toolchain.sh` fetches it by digest.
- Whether path C is the right path, and whether the 3200 tables or the 1600 grids are covered at all, are the open
  questions of [CODEC2_LICENCE_PATHS.md](CODEC2_LICENCE_PATHS.md). The kit only makes path C possible.
