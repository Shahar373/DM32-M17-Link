# RX-only physical integration checklist: the gateway on `oldsdr` (operator procedure)

**Nothing in this checklist transmits.** `radio.tx_enabled` stays `false` throughout, nobody arms the radio, and the
Pluto's TX path stays idle (attenuation −89.75 dB). If any step seems to need transmission, stop: it belongs to PL-15,
which is a separate decision. Telegram stays in `mock` mode. Honest answers: PASS, FAIL, NOT DONE.

Evidence label for what you record: HARDWARE (operator, the gateway application). The lab bridge's results are not
this checklist's results. Record in [OPERATOR_EVIDENCE.md](OPERATOR_EVIDENCE.md).

## Before you start

- [ ] The release is installed (`install.sh` self-test passed: autonomy off, exactly one `m17link_sdr`).
- [ ] The lab bridge script is **stopped** and not holding the Pluto (one program owns the device; PL-9 shows the gateway
      refusing a second owner).
- [ ] `deployment/raspberry-pi/profiles/oldsdr-lab.toml` copied to `/etc/m17link-gateway/vehicle-gateway.toml`.
- [ ] `m17link-vgw check-config --config /etc/m17link-gateway/vehicle-gateway.toml` prints OK. It must show
      `backend = pluto`, `receiver = modem`, `tx_enabled = false`, `autonomy.enabled = false`.
- [ ] You know your lab values for: RX gain mode and gain, the correction used on RX, the DM32's transmit power.

## Steps

| # | Step | Expect | Record |
|---|---|---|---|
| 1 | `start.sh`, then `status.sh` | health ok; `radio.state = connected`; `tx_check.reason = tx_disabled` | `status.json`, `radio.json` |
| 2 | In `radio.json`: `health.modem.receiver_selection` | `requested = modem`, `active = modem`, `fallbacks = 0`. If `active = baseline`, read `last_fallback.reason` and stop | the block |
| 3 | In `radio.json`: `health.rx_lo` | 431800000 (`frequency − lo_offset`); the Pluto's own readback may differ by a few Hz | number |
| 4 | Idle channel for 60 s | channel state `IDLE`, not `busy`; `afc.noise_floor_dbfs` stable. A persistent `busy` with nothing transmitting is the lab's earlier false-busy symptom: record `activity` and `afc`, change nothing, stop | `radio.json` three times, 20 s apart |
| 5 | DM32 sends one SMS (your own callsign, your own test setup) | the gateway receives it, text exact, Hebrew intact; `carrier_offset_hz` near your known offset | message, `radio.json` |
| 6 | Repeat step 5 ten times, one message at a time | decoded count out of 10; for each miss, `rx_invalid` and the time | table of 10 |
| 7 | Watch the channel while the DM32 transmits | `busy` during, back to `IDLE` within seconds after (G1 / PL-11) | `radio.json` before, during, after |
| 8 | Unplug the Pluto's USB cable, wait, plug it back | state goes to `reconnecting`, channel is `unknown` (`channel_unknown`), then `connected` again; nothing was sent | journal lines |
| 9 | Compare with the lab: same DM32 messages as LAB-1, decoded 10/10? | PASS only if the gateway matches | note |
| 10 | `collect-evidence.sh`, then fill in the form | archive created, secrets absent | the archive |

## Stop conditions (any one: stop, collect evidence, change nothing)

- the state is not `connected`, or `receiver_selection.active` is `baseline` unexpectedly;
- the channel stays `busy` or `unknown` for more than a minute with nothing on air;
- `tx_check.reason` is anything other than `tx_disabled`;
- anything transmits, or the Pluto's TX LED/attenuation changes from idle.

## After this checklist

Only when steps 1 to 9 pass, and only by your own decision: PL-15 (one transmission, armed, lowest power, dummy load or a
legal test setup), then PL-16 (20 cycles, with the timing summary saved). Both are in the validation matrix.
