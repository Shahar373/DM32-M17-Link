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
- `firmware`: manual dispatch only; builds the profiles and runs RadioFoundry host tests, never flashes

## 5. Hardware gate
**No step below may be done by automation or by an AI agent.** Each step needs the licensed operator to be present
and to approve it explicitly, in writing, in the session log. Stop at any unexpected result.

| Step | Pre-conditions | Operator action | Record |
|---|---|---|---|
| G0 Backup | Radio on stock DM32.NRF.01.049 | Read and save the stock codeplug and calibration with the vendor CPS. Note the board revision | File hashes |
| G1 Flash `daily-rx-only` (or `lab-rx-only`) | G0 done; image built by `build_profiles.sh`, `tx` stub check passed; RadioFoundry's flashing procedure read (bootloader: PTT+SK1 at power-on; protected flash regions untouched) | Flash with RadioFoundry's loader. Keep the stock firmware file for recovery | Loader log, image sha256 |
| G2 RX regression | G1 | Check FM RX, DMR RX (repeater/hotspot), airband RX, broadcast RX. Press PTT on each: it must show "TX inhibited" and the SDR must see no carrier | Checklist, SDR waterfall screenshots |
| G3 SDR captures | RSP1B, authorized signals only | `adapters/soapy/m17_soapy_rx.py --record` on own or licensed M17 signals | SigMF files (`m17link:synthetic: false`) |
| H1 Bench TX | Licensed operator; dummy load + attenuator; own licensed frequency; lowest power; TX-capable profile built | Key briefly into the dummy load only | Deviation, occupied bandwidth, ACP, TX stop at watchdog and maximum duration |
| H2 Host TX via KISS | H1 passed; `daily` image (TNC integrated, overlay 0002) | `KissClient.request_tx_arm()`, confirm on the radio, send one test packet into the dummy load | TNC counters, SDR decode |

The full checklist, artifacts and recovery steps are in [READINESS_KIT.md](../hardware/READINESS_KIT.md).
Airband and broadcast TX are never tested. Those frequencies are refused in every profile.
