# Building the DM32 firmware on Windows (WSL 2)

These steps build the firmware images, run the host tests and make an LGPL relink kit on a Windows PC, inside
WSL 2 (Ubuntu 24.04). They **only build**. Nothing here connects to, flashes or keys a radio: flashing is the
operator-approved procedure in [OPERATOR_VALIDATION.md](../release/OPERATOR_VALIDATION.md).

The commands were run in a Linux container with the same Ubuntu packages (Phase 6). **They have not been run on a
Windows machine with WSL yet**; report anything that differs.

## 0. The one-command build kit (Phase 7)

After steps 1–2 below, and a clone (step 3's first command), one script does the rest from a **pinned, tested
commit**:

```bash
cd ~/DM32-M17-Link && firmware/scripts/wsl_build_kit.sh --commit TESTED_COMMIT --relink --install-deps
```

`TESTED_COMMIT` is the commit named in [TEST_REPORT.md](TEST_REPORT.md) ("Phase 7 tested commit"). The kit runs these
steps and stops at the first failure:

1. Checks out the branch `claude/stoic-goldberg-go1z0c` at that commit, detached. It refuses a dirty tree, or a
   commit that is not on the branch.
2. Checks the packages it needs (`--install-deps` installs them with `apt-get`).
3. Fetches the pinned toolchain and RadioFoundry and checks their sha256.
4. Builds both RX+TX images, with the link checks (TX guard, 1600, KISS).
5. Writes `SHA256SUMS.txt`.
6. Runs RadioFoundry's static stack check.
7. Runs the offline preflight in files-only mode (`--release-only --rxtx`).
8. With `--relink`, makes the LGPL relink kit and checks that it rebuilds the image bit for bit.
9. Exports everything to `C:\m17link\build-<sha12>` (`/mnt/c/...`), with a `BUILD_INFO.txt` that says what the
   files are and are not.

With `--relink`, set `CODEC2_COPYING` to Codec 2's `COPYING` file (the LGPL-2.1 text) if you will hand the kit to
anyone. Without it, the kit says so and leaves the text out.

It never flashes, never opens a serial port and never transmits. Before any install, do the NRF-049 backups first
([RECOVERY.md](../hardware/RECOVERY.md), DM32-Trunking's procedure), then follow
[RXTX_OPERATOR_TEST_PLAN.md](../release/RXTX_OPERATOR_TEST_PLAN.md).

Two runs of the same commit give the same SHA-256. Compare yours with the one in TEST_REPORT.md: a different hash
means a different toolchain, tree or commit. Stop and report it.

Sections 1–7 below are the same steps done by hand.

## 1. Install WSL 2 and Ubuntu (Windows PowerShell, as administrator, once)

```powershell
wsl --install -d Ubuntu-24.04
```

Restart when asked, open "Ubuntu 24.04" from the Start menu and create the Linux user it asks for.

## 2. Packages (Ubuntu shell)

```bash
sudo apt-get update
```

```bash
sudo apt-get install -y build-essential git curl python3 python3-pip python3-venv cmake zlib1g-dev
```

Work inside the Linux file system (`~`), not under `/mnt/c`: builds there are many times slower and file modes
break scripts.

## 3. Get the sources

```bash
cd ~ && git clone https://github.com/Shahar373/DM32-M17-Link.git
```

```bash
cd ~/DM32-M17-Link
```

```bash
firmware/scripts/fetch_toolchain.sh
```

```bash
firmware/scripts/fetch_radiofoundry.sh
```

- `fetch_toolchain.sh` downloads csky-elf-gcc 14.2.0 (RadioFoundry's container image layer) and checks its sha256
  against `firmware/upstream.lock`.
- `fetch_radiofoundry.sh` clones RadioFoundry and PR 1593 at the pinned commits into `firmware/_work/` with their
  submodules (FreeRTOS, c2fx, ...).

## 4. Build the images

```bash
M17LINK_FW_TREE=firmware/_work/pr firmware/scripts/build_profiles.sh m17link-daily m17link-experimental
```

`build_profiles.sh` applies `firmware/overlays/*.patch` once, builds each profile into
`firmware/_work/pr/build/m17link-<profile>/`, prints FLASH/RAM and checks the binaries (TX guard linked, no RAM-stub
entry, Codec 2 1600 linked, KISS TNC linked). Then it prints each image's sha256: two builds of the same commit give
the same hash.

The stack check per task:

```bash
cd firmware/_work/pr && make -s BOARD=dm32 BUILD=build/m17link-m17link-daily CSKY_GCC_DIR=$HOME/DM32-M17-Link/firmware/_work/toolchain/opt/csky-elf/bin/ $(../../scripts/build_profiles.sh --vars m17link-daily) stack-check; cd ~/DM32-M17-Link
```

## 5. Host tests

RadioFoundry's host tests (radio core, UI flows, uiSim with the M17Link screens):

```bash
make -C firmware/_work/pr/tests/host -j"$(nproc)" run run-ui
```

This repository's C tests and the SDK tests:

```bash
cmake -S . -B build && cmake --build build -j && (cd build && ctest)
```

```bash
python3 -m venv ~/m17venv && ~/m17venv/bin/pip install numpy pytest pyside6 pyserial
```

```bash
QT_QPA_PLATFORM=offscreen ~/m17venv/bin/python -m pytest -q tests/sdk tests/integration
```

## 6. LGPL relink kit (optional)

```bash
M17LINK_FW_TREE=firmware/_work/pr firmware/scripts/make_relink_kit.sh m17link-daily ~/relink-m17link-daily
```

See [LGPL_RELINK_KIT.md](LGPL_RELINK_KIT.md). It ends with "relinked image identical: OK" or fails.

## 7. Getting files to Windows

From Windows Explorer the WSL files are at `\\wsl$\Ubuntu-24.04\home\<user>\`. The images under
`firmware/_work/pr/build/` are for local verification. Do not publish an image that links the codec until the licence
question in [CODEC2_LICENCE_PATHS.md](CODEC2_LICENCE_PATHS.md) is decided.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `run firmware/scripts/fetch_toolchain.sh first` | the toolchain is missing, or `M17LINK_FW_WORK` points elsewhere |
| `the tree carries a different overlay set` | the tree was patched by another commit's overlays: `cd firmware/_work/pr && git checkout -- . && git clean -fdx` |
| `c2fx.h: No such file` in host tests | submodules missing: rerun `fetch_radiofoundry.sh`, or set `RFOUNDRY_THIRD_PARTY` to a directory holding `c2fx/` |
| very slow build | the checkout is under `/mnt/c`: clone into `~` instead |
| objects rebuilt after changing variables | expected: RadioFoundry deletes a build directory's objects when its flags change |
