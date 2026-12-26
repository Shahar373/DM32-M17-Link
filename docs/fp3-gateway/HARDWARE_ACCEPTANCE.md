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

### E, sending and calls over the cable

Only with `m17link-fp3-full` on both radios, after stages 0 to 4 of the firmware session's two-radio plan have passed. **Dummy loads, lowest power, a hand on the plug.** These steps are the
gateway's side of that plan's stage 5 and need the same approval. Start with everything off.

| # | Step | Expected | Result |
|---|---|---|---|
| E5 | `[hdlive] enabled = true`, nothing else. Ten calls of 30 s from SHAHAR-1 | ten recordings without a gap; **the radio never keys**; its PTT works after each call | |
| E6 | The same with the IMBE library: live listening, recording, Telegram | clear speech, once | |
| E7 | `[hddata] transmit = true`, `real_transmit = false`; send a text | refused, "switched off in the configuration"; no carrier | |
| E8 | `real_transmit = true`; radio not armed; then in standard M17 mode; then with TX inhibit | three different reasons; no carrier | |
| E9 | Host TX allowed on the radio, page armed: one HD text, then a 10 kB file | delivered; same file | |
| E10 | Pull the cable during the file; put it back; Resume | "interrupted" or "unknown"; nothing keys by itself; Resume sends the rest | |
| E11 | `[hdlive] transmit` and `real_transmit = true`: push-to-talk for 5 s, then 30 s | "asking", then "on air"; heard at SHAHAR-1; it ends with the key | |
| E12 | During a push-to-talk: the radio's own PTT; in another one TX inhibit; in another one close the browser | ends within 1 s; at once; within 1 s | |
| E13 | Pull the cable in the middle of a call, each way | the carrier ends by itself: 0.9 to 1.1 s expected from simulation ([PTT_TIMING](../fp31/PTT_TIMING.md); first written as 0.7 s), record it; over 1.9 s fails; the radio's PTT works; nothing keys after reconnecting | |
| E14 | Speak while SHAHAR-1 is talking | refused, "channel busy"; nothing is sent later | |

## F. Stopping the radio from the gateway

**Dummy load, lowest power.** `m17link-fp3-full`, one text at a time. "Busy" is a second radio that transmits on the channel. Until F1 to F6 have passed, TX inhibit on the radio is the only stop to rely on.

| # | Step | Expected | Result |
|---|---|---|---|
| F1 | Arm both sides, then Disarm on the page | "The radio confirmed"; the radio's screen shows Host TX off | |
| F2 | Channel busy, send a text, Disarm while it waits, clear the channel | confirmed, "it took back the message"; no carrier within 30 s | |
| F3 | The same with TX inhibit, with Cancel, and with `systemctl stop` | the same; after Cancel the radio stays armed | |
| F4 | Disarm during a 30 s recording, an HD DATA file, an HD LIVE push-to-talk | carrier ends within 1 s | |
| F5 | Pull the cable, then Disarm; put it back after 5 s | "NOT confirmed: no connection"; then "confirmed, only after the connection came back" | |
| F6 | Switch the radio off, then Disarm | never "confirmed" | |
| F7 | Disarm while the radio hands a call over (`voice_rx` or `[hdlive]` on) | "it is receiving"; confirmed within 1 s after the call; **the radio's PTT works, nothing keys** | |
| F8 | Kill the service with `kill -9` while armed; start it again within 30 s | the radio is disarmed at the first contact | |
| F9 | The first step with FP2.1 instead: F2 | "it may still be transmitted", and it is | |
