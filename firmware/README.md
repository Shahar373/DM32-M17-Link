# M17Link Firmware (DM32-UV)

The firmware is **RadioFoundry** (MIT), pinned in `upstream.lock`, plus PR 1593 (M17), plus our overlays. We
do not copy RadioFoundry's tree into this repository. The scripts fetch it at the pinned SHAs into `firmware/_work/`,
which is git-ignored.

```
firmware/scripts/fetch_radiofoundry.sh   # main 606f3fe + PR 1593 56417e3 worktrees, submodules
firmware/scripts/fetch_toolchain.sh      # csky-elf-gcc 14.2.0, digest-verified, no Docker needed
firmware/scripts/build_profiles.sh       # applies overlays/, builds the profiles, checks the RX-only binary
```

**No script here flashes a radio, enters programming mode or keys a transmitter.** Flashing is an operator step with
an explicit approval gate; see [docs/development/BUILD_GUIDE.md](../docs/development/BUILD_GUIDE.md) §5.

| Directory | Content | Status |
|---|---|---|
| `upstream.lock` | pinned SHAs, URLs, toolchain digest | verified 2026-12-12 |
| `overlays/0001-dm32-lab-rx-only.patch` | `CONFIG_M17LINK_RX_ONLY`: the transmitter cannot key (four enforcement points) | BUILD_VERIFIED (binary check), RadioFoundry host tests pass with it, HARDWARE_UNVERIFIED |
| `overlays/0002-m17link-kiss-host-data-path.patch` | M17 KISS TNC, host data path, Tools > M17 host link | BUILD_VERIFIED, HOST_VERIFIED, HARDWARE_UNVERIFIED |
| `overlays/0003-rx-only-no-host-register-writes.patch` | RX-only: no debug-link register, memory or pin writes | BUILD_VERIFIED, HOST_VERIFIED |
| `overlays/0004-m17link-rxtx-tx-guard.patch` + `rf_tree/core/radio/m17link_tx_guard.[ch]` | RX+TX profiles: `CONFIG_M17LINK_TX_GUARD`, one local Remote TX permission for every host TX path ([TX_AUTHORIZATION.md](../docs/architecture/TX_AUTHORIZATION.md)) | BUILD_VERIFIED, HOST_VERIFIED, HARDWARE_UNVERIFIED |
| `host_interface/m17_tnc.{h,c}` | M17 KISS TNC state machine (portable C, HAL-based) | HOST_VERIFIED. **Not yet linked** into RadioFoundry |
| `profiles.md` | build profiles with measured Flash/RAM/stack | BUILD_VERIFIED |
| `board/`, `m17/`, `ui/`, `safety/` | integration notes per area | design |

## What PR 1593 already contains (audited, not written by us)

- M17 voice RX/TX (Codec 2 3200 via c2fx), packet SMS, BERT, contacts and 27 DM32 UI screens.
- PHY: TX through the HR_C7000 timeslot path (RRC 0.2 approximation); RX through a soft modem.
- Off by default (`CONFIG_M17=n` on main). Upstream's on-air record (its docs, not ours) says voice works with robotic
  audio. Packet SMS is written but not verified on air.
- Missing: Codec 2 1600 voice+data, data streams, encryption, and any host data path for M17 (only debug-link
  command 44).

## Integration plan for the KISS TNC (next firmware step, not done)

1. **A personality of its own.** RadioFoundry's host link already gives `0xC0` (KISS) to the APRS TNC, where port 0 is
   AX.25 (`core/aprs/aprs_host.c`). M17 KISS therefore becomes a separate, setting-selected mode of the host link
   (`hostlink_mode_t`: `HOSTLINK_M17KISS`), off by default. Selecting it disables the APRS KISS claim of `0xC0`.
2. **RX first (lab-rx-only).** Hook `m17_tnc_rx_lsf/stream/packet/lost` into the M17 receive path (`core/m17/m17_rx.c`,
   `radio_m17_inbox`). This gives the host every decoded M17 frame with no TX code involved.
3. **Packet TX.** Map `hal.tx_packet` to `radio_m17_packet_tx_prepare()` (SMS, type `0x05`, with the radio's own
   callsign as source) through the radio task. Arming = the `TX_ARM_REQUEST` plus a confirmation screen on the radio
   (UI: "Allow host TX? [OK]/[Back]"), cleared at power-up, on a channel change and on `TX_DISARM`.
4. **Stream TX** needs an engine change: the PR's engine pulls Codec 2 frames from the local vocoder, not from the
   host. That is the last step.
5. Memory: `sizeof(m17_tnc_t)` = 1,232 B. The m17-voice-packet profile has 17,320 B of RAM free. The TNC never
   copies an 823-byte buffer on the stack.
