<!-- SPDX-License-Identifier: MIT -->
# Supervised acceptance with both DM32 radios

**All of this is still to be done.** Stop at the first unexpected keying. Transmit only into a dummy load or a legal test setup, at the lowest power, with your callsign.
Write PASS, FAIL or NOT DONE with the time. After each stage: Diagnostics → export, and `m17gw logs`.

## A. Installation, receive only (RSP1B, no DM32 connected)

| # | Step | Expected | Result |
|---|---|---|---|
| A1 | `m17gw preflight --profile rsp1b` | no FAIL | |
| A2 | `m17gw activate NAME --profile rsp1b --start` | "the gateway answers"; old messages, stations and recordings are there | |
| A3 | Open the page through Tailscale, on the phone, in Hebrew | works as before | |
| A4 | SHAHAR-1 sends a Hebrew text, a position, a DT1 report, a 10 s call | each once; text exact; in Telegram as before | |
| A5 | Radio → Lend the RSP1B; open another SDR program; close it; take it back | both work; the page stays up | |
| A6 | `m17gw rollback --start`, then activate again | the original service runs again with all data | |
| A7 | 24 hours | no restart, memory steady, temperature below 75 °C, no throttling | |

## B. DM32 on the cable, transmitting off (`dm32`, `tx_enabled = false`)

The cable's data line is also the radio's PTT line. **Dummy load on, a hand on the plug.**

| # | Step | Expected | Result |
|---|---|---|---|
| B1 | `m17gw serial`; copy the port line | exactly one CH340 | |
| B2 | Start with profile `dm32`; watch the radio | **it never keys**, also when the program starts and stops | |
| B3 | Radio page | SHAHARG1, firmware version, capabilities | |
| B4 | SHAHAR-1: text to SHAHARG1, text to everybody, position, DT1 | each once; "to everybody" shown as such | |
| B5 | A long call while the gateway runs | no keying; `writes_while_radio_sending` = 0 | |
| B6 | Pull the cable, put it back; turn the radio off and on | reconnects by itself; nothing is sent | |
| B7 | `voice_rx = true`; one call | one complete recording | |
| B8 | Change the channel on the radio | the page does **not** notice (R7). Write down what happens | |

## C. Standard M17, transmitting (`tx_enabled = true`, dummy load)

| # | Step | Expected | Result |
|---|---|---|---|
| C1 | Start; before arming, send a text | it waits; nothing is on air | |
| C2 | Arm on the page, allow Host TX on the radio | the text leaves once; "transmitted", not "delivered" | |
| C3 | A text from Telegram | once at SHAHAR-1 | |
| C4 | A text while SHAHAR-1 is talking | it waits for the end | |
| C5 | Pull the cable during a transmission | the radio stops; the text is "unknown"; after reconnecting nothing repeats | |
| C6 | Restart the service with a waiting text | held | |
| C7 | PTT on the radio while a text waits | the radio's operator goes first | |
| C8 | `voice_tx = true`; a 5 s and a 40 s voice note from Telegram | complete, the radio stops each time | |

## D. Both receivers (`dual`, transmitting off, then on)

| # | Step | Expected | Result |
|---|---|---|---|
| D1 | Five texts and one call from SHAHAR-1 | each once on the page and in Telegram; Receivers table counts both | |
| D2 | Pull the SDR; put it back | the DM32 goes on; an alert, then recovery | |
| D3 | Pull the DM32 cable | the RSP1B goes on receiving; transmitting is impossible | |
| D4 | The gateway transmits | the RSP1B is overloaded for that moment and recovers; its own transmission is not shown as received | |

D4 has never been measured. Keep the SDR antenna away from the DM32 or use an attenuator: **a strong transmitter beside the RSP1B can damage its input.**

## E. HD, laboratory only

Firmware `m17link-fp3-hd-lab` on the gateway radio, after the firmware plan [HARDWARE_PLAN.md](../fp3/HARDWARE_PLAN.md) has passed.

| # | Step | Expected | Result |
|---|---|---|---|
| E1 | RSP1B with `hd_data = true`: an HD object on air | on the HD DATA page, byte for byte | |
| E2 | The same through the DM32 | the same; sending is refused with the reason | |
| E3 | RSP1B with `hd_live = true`: an HD LIVE call | recorded; playable where the IMBE library is installed | |
| E4 | CPU with both on | below 60 % of one core, no overflows | |
| E5 | HD DATA and HD LIVE **sending** | not possible: waits for R1, R2 and R3 | n/a |
