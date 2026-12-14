# Hardware support

**What was tested, and where.** All work in this phase ran on **x86-64 in a Linux container**. The home station has
**not** been run on a Raspberry Pi, on an ARM64 machine, or under ARM emulation. **No SDR, no DM32 and no USB device
was connected.** Everything below about ARM64 and about real receivers comes from vendor documentation and package
indexes (checked December 2026), not from measurement. The levels are kept apart:

| Level | Status |
|---|---|
| Ran on x86-64 (container) | ✔ all tests, the demo, the performance scenarios, a 60 min soak |
| ARM64 dependency availability | ✔ checked from package indexes: fastapi/uvicorn/pydantic/numpy have aarch64 wheels; SoapySDR 0.8.1 is packaged for arm64 in Debian bookworm/trixie and Ubuntu noble; SDRplay API 3.15.2 and SDRconnect 1.0.12 ship arm64 builds |
| ARM64 cross-build | ✘ not done (the native core `libm17link` is built on the Pi by `install.sh` with CMake) |
| Emulated ARM (qemu) | ✘ not done |
| Physical Raspberry Pi 5 | ✘ not done: the operator's first install is the first Pi run (see HANDOFF.md) |

## Raspberry Pi 5

* 64-bit Raspberry Pi OS (Debian 12 bookworm or 13 trixie). Python ≥ 3.11 (bookworm has 3.11, trixie 3.13).
* **USB power.** The Pi 5 supplies 1.6 A in total to its USB ports only with the official 5 V / 5 A supply. With a
  weaker supply it limits them to 600 mA (`usb_max_current_enable=1` in `config.txt` overrides this, at your own
  risk). An RSP1A/RSP1B draws about 200–300 mA, which is fine. A Pluto plus other devices may need a powered hub.
  The System health page shows the firmware's under-voltage and throttling flags when they are exposed. Discovery
  reports each USB device's declared `bMaxPower`. It does not detect the 600 mA mode (see KNOWN_ISSUES.md).
* Cooling: the active cooler is recommended. The System health page shows the CPU temperature and throttling flags
  when the firmware exposes them.
* Storage: an SSD (USB or NVMe HAT) is preferable to a microSD card for a database that is written all day. The
  station defaults (WAL, batched commits, retention) keep writes modest.

## SDRplay RSP1A / RSP1B (Profile A)

USB vendor `1df7`. Products: `2500` RSP1, `3000` RSP1A, `3010` RSP2, `3020` RSPduo, `3030` RSPdx, `3050` RSP1B,
`3060` RSPdxR2. `m17link-home discover` recognises them read-only from sysfs.

Two driver stacks work with the existing receiver (`sdr/m17link_sdr`). Choose **one**: running both on one RSP is
expected to conflict (this is an inference, not verified).

### Option 1: SDRconnect headless (recommended)

* SDRplay's SDRconnect 1.0.12 has a Linux ARM64 build with `SDRconnect_headless` (headless since 1.0.7, marked
  experimental). The receiver's `sdrconnect` source connects to its WebSocket API (spec 1.0.4) on loopback.
* The port in SDRplay's own example is 5454. **The default port of the Linux headless build was not verified.** Check
  it and set `[receiver] port` in `sdr_rx.toml`.
* Its `install.sh` needs `libasound2t64`. That works on trixie and Ubuntu 24.04. On bookworm it reports "not supported"
  and the dependencies have to be installed by hand.
* It appears not to need `sdrplay_apiService` (inference from its packaging).

### Option 2: SDRplay API + SoapySDRPlay3

* SDRplay API 3.15.2 (`SDRplay_RSP_API-Linux-3.15.2.run`) contains amd64/arm64/armhf builds. Officially it supports
  Ubuntu LTS ≤ 24.04, and Raspberry Pi OS is not officially tested. It installs `sdrplay_apiService` and
  `sdrplay.service` (root), plus a udev rule.
* SoapySDRPlay3 (MIT) is **not packaged** in Debian, Ubuntu or Raspberry Pi OS. Build it from source against
  SoapySDR 0.8.1, which is packaged (`libsoapysdr-dev`, `python3-soapysdr`). Release 0.5.2 targets API 3.15. Recent
  tags say they contain AI-generated code: review them before use.
* Field reports (anecdotal): `activateStream` failures on the Pi 5, and the RSP not re-detected after a reboot until the
  service is restarted. The receiver unit is ordered `After=sdrplay.service` for this reason.

### Licensing: the SDRplay libraries are never redistributed

The SDRplay API licence (effective 12 Jan 2021) allows use with SDRplay hardware only and does **not** allow
redistribution. M17Link does not ship, download or install any SDRplay binary. `m17link-home discover` reports whether
`libsdrplay_api.so.3`, the SoapySDRPlay3 module and `sdrplay.service` are present, and says where the operator gets
them. Nothing in this repository modifies the RSP's firmware (the RSP has no
user-updatable firmware path that M17Link would use).

## ADALM-Pluto (optional, untested)

* USB `0456:b673` (normal) and `0456:b674` (DFU, firmware update mode: discovery warns and **does nothing**).
* For 70 cm reception no firmware change is needed: stock firmware covers 325–3800 MHz. M17Link never writes Pluto
  firmware.
* SoapyPlutoSDR is packaged only in Debian testing/unstable, so build it from source on bookworm/trixie/noble. libiio
  is packaged (0.24 / 0.26 / 0.25).

## DM32 (Profile B)

The DM32 is handled entirely by the existing gateway (`gateway/`). The home station does not open the serial port.
Discovery lists USB-serial adapters read-only so the operator can find the right `/dev/serial/by-id/...` for the
gateway's own configuration.

## Discovery command (read-only)

```bash
m17link-home discover            # text report
```

```bash
m17link-home discover --json
```

Discovery reads `/sys/bus/usb/devices`, `/dev/serial/by-id`, the lock files in `/run/m17link`, the installed
libraries and Soapy modules, and the state of `sdrplay.service`. It never opens a device node, never sends a USB control request, and never
writes anything. Its exit code is 1 when it finds a problem (for example no receiver, no access permission for the
current user, or a Pluto in DFU mode).

## One owner per device

The receiver worker takes an exclusive `flock` on `/run/m17link/m17link-<key>.lock`, where the key is derived from the
device. A second worker, or the gateway using the same convention, gets exit code 75 and a clear message instead of
two processes fighting over one USB device. The home station service has `PrivateDevices=yes` and cannot open devices
at all.

## Simulated receiver

`[receiver] adapter = "simulated"` (used by `m17link-home demo`) runs the receiver's own `SessionLog` and `Bridge` with
`MockBotApi`. It never opens hardware, a serial port or a network connection. Every message and device name is
labelled SIMULATED, and the dashboard shows a SIMULATED banner on every page.
