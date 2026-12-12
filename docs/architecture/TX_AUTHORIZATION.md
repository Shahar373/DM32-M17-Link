# TX authorization in the RX+TX images

Applies to the profiles `m17link-daily` and `m17link-experimental` (`CONFIG_M17LINK_TX_GUARD=y`, overlay
`firmware/overlays/0004-m17link-rxtx-tx-guard.patch`, sources `firmware/rf_tree/core/radio/m17link_tx_guard.[ch]`).
The historical RX-only profiles are unchanged: overlay 0004 leaves them byte-identical (checked: `daily-rx-only-novoice`
and `daily` give the same SHA-256 with and without it at one commit time).

**Status: IMPLEMENTED, BUILD_VERIFIED, HOST_VERIFIED (unit test and UI simulator). HARDWARE_UNVERIFIED.** A passing
build or host test says nothing about RF behaviour on the radio.

## Principles

1. **Local PTT stays normal.** Pressing the radio's own PTT on a supported, authorized channel transmits as in
   upstream RadioFoundry. The guard adds nothing to that path except the 30-second injected-input hold below, which a
   physical key press ends.
2. **Every host-originated transmission needs local operator authorization.** One permission, *Remote TX*, set in
   Tools > M17 host link on the radio itself:
   - It is **off** at every power-up.
   - Only the radio's own keys can turn it on. The "Remote TX?" screen offers No first; the service call refuses the
     grant unless the last input came from the physical keypad and no injected key is held.
   - It lapses after **10 minutes** without remote use (`M17LINK_REMOTE_TX_IDLE_MS`).
   - It is dropped when TX inhibit is switched on.
   - The operator can turn it off at any time from the same row.
3. **No unrestricted remote PTT and no bypass by register writes.** In the guard builds the debug link refuses SoC
   register, memory, pin and RF-chip writes (the overlay 0003 code, now also on for `CONFIG_M17LINK_TX_GUARD`), and
   hardware-option changes (`HWOPT` set). There is no jump to RAM code (`CONFIG_STUB_ENTRY=n`).
4. **Host input can never clear TX inhibit.** A settings change that turns TX inhibit off is honoured only if the last
   input came from the physical keys within the last 5 s; otherwise the inhibit is kept (counted as `inhibit_kept`).
5. **Upstream protections are kept, not replaced:**
   - hardware band limits (`TXDENY_BAND`, board code);
   - power within the board's limits;
   - busy-channel lockout (`TXDENY_BUSY`);
   - TX time-out (`RADIO_TOT_DEFAULT_S` 180 s, per-channel `tot_s`);
   - watchdog;
   - battery and thermal holds;
   - airband AM and broadcast FM TX refused (`TXDENY_AM`, `TXDENY_BCAST`);
   - the persisted runtime TX inhibit (`SETTINGS_RS_TX_INHIBIT`);
   - the IP-address checks of Web Control and rigctld (PC on the cable only);
   - Web Control's PTT time limit;
   - M17's callsign requirement.

   No overlay disables or weakens any of these.

## Every TX path and its gate

| Source | Path into the radio | Gate in the guard builds | Refusal seen by the host |
|---|---|---|---|
| Radio's own PTT and keys | input scan → `radio_sm` | upstream protections only | – |
| Injected PTT (Debug Link `DL_CMD_PTT`, Web Control PTT) | `input_inject_ptt` | Remote TX | `INPUT_INJ_BAD` |
| Injected keys that can transmit (PTT, emergency, tone burst, side and home keys) | `input_inject_keys`, `post_direct` | Remote TX | `INPUT_INJ_BAD` |
| Menus driven by injected keys | `tx_held()` / `tx_check()` | 30 s hold after injected input while Remote TX is off; a physical key ends it | "Radio refused to send" (`TXDENY_REFUSED`) |
| rigctld `set_ptt` | `radio_req_ptt` | Remote TX | `-RIG_ERJCTED` |
| USB-audio host PTT | `ptt_request` (arg 2) | Remote TX | PTT ignored |
| DMR IP Gateway, host packets to air | `ipGatewayIPToAir`, `RawToAir` | Remote TX | packet dropped |
| Debug Link DMR data: SMS, call alert, radio check, IP send, emergency | `debuglink_dmr_data` | Remote TX | `DL_ST_REFUSED` |
| M17 KISS host TX (packets, data streams, host-encoded voice+data) | `m17link` TNC | its own "Host TX?" arming (overlay 0002). In guard builds only the physical keys can answer Yes. 30 s host silence or a channel change disarms it | KISS TX refused |
| Debug Link register, memory, pin, RF-chip writes; HWOPT set | `debuglink_chipreg`, `debuglink_hwopt` | always refused | `DL_ST_REFUSED` |
| Debug Link RAM stub | `stub_entry_request` | not linked | – |
| TX inhibit off by any settings change not made on the keypad (host-injected menu keys, a settings write over the network or the debug link) | `use_settings` | refused unless the physical keys were used within 5 s | inhibit stays on |

`build_profiles.sh` and `tools/preflight/m17link_preflight.py --rxtx` check the image itself for each RX+TX profile:
- the board's `tx()` is the real one, not the RX-only stub;
- the guard functions are linked;
- there is no RAM-stub entry;
- the KISS TNC is linked.

## Runtime view

`m17link` on the Debug Link prints:
- `m17link.tx_guard=1`;
- `remote_tx`;
- the grant, refused-grant, revoke and expiry counts;
- `inhibit_kept`;
- per source (`remote_inject`, `remote_rigctl`, `remote_ipgw`, `remote_dl_data`, `remote_host_ptt`, `remote_menu`), how
  many uses were allowed and refused.

## Tests

| Test | What it shows | Result |
|---|---|---|
| `m17linkTxGuardTest` (RadioFoundry `tests/host`, overlay 0004) | off at power-up; the host cannot grant; local grant; idle lapse; revoke; 30 s injected hold; a local key ends the hold; the MENU refusal count; the 5 s inhibit rule | 36 checks, 0 failed |
| `run-ui` (uiSim with the guard on) | Remote TX row defaults to Off; No is first; local keys allow and then turn it Off; injected keys can neither allow Remote TX nor answer the M17 "Host TX?" question; layout on every display class | PASS, 11,975 screens, 0 problems |
| Full RadioFoundry host suite with overlays 0001–0004 | regressions in radio, DMR, networking, UI | see [TEST_REPORT.md](../development/TEST_REPORT.md) |
| `tests/tools/test_preflight.py` | `--rxtx` passes a correct image and fails each missing proof (guard off, stub entry on, RX-only flags, stub `tx`, missing guard symbol, RAM stub) | 26 tests pass |

## What is not proven

- That the radio transmits correctly, within band, power and deviation limits. This needs the bench plan in
  [RXTX_OPERATOR_TEST_PLAN.md](../release/RXTX_OPERATOR_TEST_PLAN.md): reception first, then separately approved
  transmission into a dummy load in an isolated lab.
- That the HR_C7000 and FD6818 behave as upstream assumes on this board revision.
- Physical-key detection relies on the input task's source tracking: `INPUT_SRC_KEYS` and no injected key held. A host
  that can drive the keypad matrix electrically is outside this model.
