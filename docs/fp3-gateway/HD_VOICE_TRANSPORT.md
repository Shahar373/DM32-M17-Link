<!-- SPDX-License-Identifier: MIT -->
# HD LIVE over the DM32's cable, on the gateway's side

The contract is [HD_VOICE_SERIAL.md](../fp3/HD_VOICE_SERIAL.md) (host contract revision 3), owned by the firmware session. It took over this session's proposal A, which used to be on this page.
**SIMULATION only. No radio has done this, and no real IMBE codec was used in the tests.**

## Parts

| Part | File (under `gateway/vgw/m17link_vgw/`) |
|---|---|
| Framing, turns, flow control | `hddata/m17link_hd/liveif.py`, the firmware session's module, unchanged |
| Permission, one call at a time, results | `radio/dm32/hdvoice.py` |
| Nothing is written during a received call | `radio/dm32/line.py`, `radio/dm32/__init__.py` |
| Decode, encode, listen live | `core/live.py`, with the operator's own IMBE library |
| Push-to-talk, recorded voice, Telegram | `core/ptt.py`, `core/voice.py` |
| Simulated radio and partner | `radio/dm32/hdsim.py` (`LivePeer`) |

## What happens

- **A received call** is kept bit for bit, with its lost units marked. It is played on the page, live and later, and goes to Telegram once, under the same rules as other voice. Without the
  codec it is kept and shown as "codec missing". Heard by the RSP1B as well: one recording, the copy with fewer gaps.
- **Push-to-talk** asks the radio for the channel; the page says "asking" until the radio reports *on air*. What was not on air is not kept and never sent later. The page names the
  reason before a press, too.
- **A recorded message or a Telegram note** goes out as HD LIVE only when chosen on the page or with `outbound = "imbe_4400"`. It waits for its turn like every message. If its call was on air
  and the end is unknown, it is "unknown" and not repeated.
- **IMBE and Codec 2 never replace one another.** If the chosen one cannot be used, nothing is sent and the reason is shown.
- **Firmware without bits 18 and 19** gets no voice operations at all. The page says that this firmware does not offer it.

## Settings

`[hdlive]`, everything off: `enabled` (receive), `transmit`, `real_transmit` (through a real radio), `outbound`. `radio.tx_enabled`, arming on the page and Host TX on the radio are needed as well.

## To be measured on the radios, before any use

1. Both directions on the line without a latch and without a false PTT. The data line **is** the PTT line. 2. Whether every byte arrives while the radio transmits.
3. PTT during a received call. 4. The end of a computer's call when PTT is held. See [stage E](HARDWARE_ACCEPTANCE.md).
