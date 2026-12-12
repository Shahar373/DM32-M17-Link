# Build guide

## 1. Host (Linux, Raspberry Pi OS 64-bit)
Requirements:
- CMake ≥ 3.16 and a C11 compiler
- Python ≥ 3.10 with numpy, pytest, pillow, pyside6; pyserial is optional
- Go ≥ 1.24 for the conformance harness

```bash
git submodule update --init upstream/m17-conformance
```

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j
```

```bash
ctest --test-dir build --output-on-failure
```

```bash
tools/scripts/build_codec2.sh
```

```bash
QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/integration
```

```bash
tests/conformance/run.sh
```

```bash
tools/scripts/package_onair.sh
```

**Sanitizers:**

```bash
cmake -S . -B build-asan -DCMAKE_BUILD_TYPE=Debug -DCMAKE_C_FLAGS="-fsanitize=address,undefined -fno-omit-frame-pointer" && cmake --build build-asan -j && ctest --test-dir build-asan -E onair_plugin_abi
```

**Outputs:**
- `build/core/libm17link.so`: the Python SDK finds it automatically, or set `M17LINK_LIB`
- `build/tools/cli/m17link`
- the plugin `build/plugins/onair/m17link-m17.so`

## 2. Windows x64
**MSVC** (the CI `windows-msvc` job):

```bash
cmake -S . -B build -G "Visual Studio 17 2022" -A x64 && cmake --build build --config Release
```

**MinGW cross from Linux:** BUILD_VERIFIED in this session, no warnings.

```bash
cmake -S . -B build-win -DCMAKE_SYSTEM_NAME=Windows -DCMAKE_C_COMPILER=x86_64-w64-mingw32-gcc && cmake --build build-win -j
```

The Windows binaries have **not been executed** yet: Wine in the build container crashes on any program.

To run Studio on Windows:

```bash
pip install numpy pyside6 pyserial
```

Then put `host/sdk/python` and `studio` on `PYTHONPATH`, and run:

```bash
python -m m17link_studio --demo
```

## 3. Firmware (build only)

```bash
firmware/scripts/fetch_toolchain.sh
```

```bash
firmware/scripts/fetch_radiofoundry.sh
```

```bash
firmware/scripts/build_profiles.sh lab-rx-only m17-voice-packet
```

- `fetch_toolchain.sh` downloads the C-SKY toolchain layer anonymously from ghcr. It checks the layer's sha256
  against `firmware/upstream.lock`.
- `fetch_radiofoundry.sh` clones RadioFoundry and PR 1593 at the pinned SHAs into `firmware/_work/` (git-ignored).
- `build_profiles.sh` applies `firmware/overlays/*.patch` and builds. For `lab-rx-only` it checks in the binary that
  the board's `tx()` is a 4-byte stub.

**These scripts never flash.** Results are in [firmware/profiles.md](../../firmware/profiles.md).

**RadioFoundry's own host tests** on the patched tree:

```bash
RFOUNDRY_THIRD_PARTY=firmware/_work/third_party make -C firmware/_work/pr/tests/host -j4
```

## 4. CI
`.github/workflows/ci.yml` has these jobs:
- `linux`: build, ctest, Codec 2, pytest, conformance, simulated TNC self-test, OnAir package
- `sanitizers`: ASan/UBSan
- `windows-mingw-cross`
- `windows-msvc`
- `windows-validation`: unpacks the Windows package on a Windows runner and runs the self-test
- `firmware`: on every push; builds the RX-only profiles, runs RadioFoundry host tests and the release preflight, never flashes
- `release`: assembles `M17Link-alpha-0.2` (install_ready false)

## 5. Hardware gate
**No step below may be done by automation or by an AI agent.** Each step needs the licensed operator to be present
and to approve it explicitly, in writing, in the session log. Stop at any unexpected result.

The hardware procedure for the operator's DM-32UV (NRF 049, RF Rev. A) is
[OPERATOR_VALIDATION.md](../release/OPERATOR_VALIDATION.md) (gates G0, HW0–HW9) with recovery in
[RECOVERY.md](../hardware/RECOVERY.md). The earlier G0–G2 table here (vendor CPS backup, Baofeng bootloader) was
written for a stock radio and is withdrawn. TX gates H1/H2 stay later and separate.

The full checklist, artifacts and recovery steps are in [READINESS_KIT.md](../hardware/READINESS_KIT.md).
Airband and broadcast TX are never tested. Those frequencies are refused in every profile.
