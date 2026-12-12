# Phases 5A and 5B: native Codec 2 research

Nothing in this folder is built into an M17Link release or the CI release job. Since Phase 5B, `c2x1600/` is copied
into the `m17link-experimental` firmware profile by `firmware/scripts/sync_tree.sh` (never into a released image).
The findings and the decision are in [docs/development/CODEC2_NATIVE_RESEARCH.md](../../docs/development/CODEC2_NATIVE_RESEARCH.md).

| Path | What it is |
|---|---|
| `fetch.sh` | Fetches c2fx 1.0.0 (`d0b42dc9`, MIT) and Codec 2 (`c7d739e5`, LGPL-2.1) at pinned commits into `_work/` (git-ignored, never committed) |
| `build_host.sh` | Builds the reference Codec 2 statically and the host bench `_work/host/c2bench` (a local tool that is never distributed) |
| `c2x1600/` | **Prototype**: Codec 2 1600 bit/s in fixed point on c2fx's kernels (MIT). The LSP quantisers are written as formulas |
| `bench/c2bench.c` | Encode or decode a file with `ref` (Codec 2) or `fx` (c2fx / c2x1600), 3200 or 1600; CPU time per frame |
| `bench/test_c2x1600.c` | Unit tests of the prototype: grid against Codec 2's codebook files, pack/unpack, 20,000 random frames, lost frames, silence |
| `bench/quality.py` | Objective comparison (STOI, log-mel distance, encoder field agreement, negative controls) → `results/quality.json` |
| `cross/codec_main.c` | One codec configuration per build, for the CK803S size/stack builds and the ARM instruction-count proxy |
| `cross/build_csky.sh` | Bare-metal CK803S links (`-mcpu=ck803s -mdsp`, O2 and Os) → `_work/csky/sizes.tsv` |
| `cross/map_breakdown.py` | Flash/RAM by object and library from a linker map |
| `cross/stack_depth.py` | Worst-case static stack of an entry point, library code included (prologues from the disassembly) |
| `c2x1600/c2x1600_env.[ch]` | Phase 5B: the LPC envelope (a changed copy of c2fx's `c2fx_envelope.c`, MIT) with a paired-bin DFT and a 2 KB cosine table, −12 % decode instructions |
| `bench/pitch_test.py` | Phase 5B: encoder pitch against signals of known pitch (clean, noisy, phone band) for both encoders, and agreement on real speech → `results/pitch.json`; `--gate` fails on regression |
| `cross/arm_profile.sh` | Phase 5B: per-function instruction profile under qemu-arm (trace by address, symbols from `nm`, begin/end markers around each codec call) → `results/arm_profile/` |
| `cross/arm_proxy.sh` | Instructions per frame on soft-float Thumb-2 under qemu-arm: a ranking between implementations, **not** a C-SKY timing |

Reproduce (Linux; Python with numpy, scipy and pystoi; cmake; for the cross part the csky-elf toolchain,
`gcc-arm-linux-gnueabi` and `qemu-user`):

```bash
research/codec2/fetch.sh
```

```bash
SANITIZE=1 research/codec2/build_host.sh
```

```bash
research/codec2/_work/host/test_c2x1600 research/codec2/_work/codec2
```

```bash
python3 research/codec2/bench/quality.py --bench research/codec2/_work/host/c2bench --out research/codec2/results
```

```bash
CSKY_GCC=/path/to/csky-elf-gcc research/codec2/cross/build_csky.sh
```

```bash
research/codec2/cross/arm_proxy.sh
```

```bash
python3 research/codec2/bench/pitch_test.py --bench research/codec2/_work/host/c2bench --out research/codec2/results/pitch.json --gate
```

```bash
FRAMES=10 OPS="DEC1600 ENC1600 DEC3200" research/codec2/cross/arm_profile.sh
```

Licences: the files in this folder are MIT. They call c2fx (MIT) and, in the host bench only, the reference Codec 2
(LGPL-2.1), which is fetched, not copied. Codec 2's test speech (`raw/*.raw`) is used from the fetched checkout and is
not committed.
