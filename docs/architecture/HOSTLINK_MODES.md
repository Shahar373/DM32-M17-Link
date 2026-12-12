# One UART, several protocols: the host-link mode selector

The DM32 has a single host port: the programming cable's UART (CH340 on the operator's cable), 115,200 baud. Four
protocols use it: M17 KISS (the M17Link TNC), PPP (the radio's IP gateway and network services), CPS (codeplug
programming) and the Debug Link. **They do not run concurrently.** RadioFoundry's host-link task
(`core/hostlink/hostlink.c`) gives the port to one protocol at a time. M17Link did not write a second selector; it
registers its TNC with this one, in place of the APRS TNC (overlay 0002, `m17link_host_start`). In `daily-aprs`, the
operator chooses M17 or APRS on Tools > M17 host link.

## States and how each is entered

| State | Entered by (on an idle port, at a request boundary) | Left by |
|---|---|---|
| idle | power-on; any time-out below | – |
| TNC (M17 KISS) | `0xC0` followed within 20 ms by a plausible KISS command byte (ports 0-2, commands 0-6, or another `0xC0`) | 30 s without a byte for it |
| PPP | `0x7E` (pppd's first LCP frame), or the Debug Link's PPP request | LCP Terminate either way, negotiation timed out, 60 s without a good frame, or a frame that starts with another protocol's first byte (those bytes go to that protocol at once) |
| CPS | an ASCII letter (a CPS request) | 10 s without a CPS byte |
| Debug Link (side protocol) | `0xA5` at a request boundary, in any state: in idle; in CPS between requests; in TNC between KISS frames | never changes the state; its frame ends |
| hotspot (MMDVM) | `0xE0` + a plausible MMDVM frame | not built in the DM32 profiles (`CONFIG_HOTSPOT=n`) |

## Properties

- **Deterministic selection.** The first byte at a request boundary decides, and the prefixes do not overlap: `0xC0`
  KISS, `0x7E` PPP, `0xA5` Debug Link, letters CPS. A boundary is the start of the port's use, a quiet gap of 3 ms or
  more, or the end of a Debug Link frame.
- **Capability negotiation.** Each protocol negotiates on its own terms. M17 KISS has `GET_INFO`, which returns the
  TNC's capability bits; an RX-only image never offers TX. PPP has LCP and IPCP. CPS has its info request. The Debug
  Link has its `INFO` op.
- **Bounded buffers.** The host link reads in 64-byte chunks. The M17 TNC has a fixed ring and staging buffer (3,848 B)
  and an 8-frame host stream ring; when full, it drops and counts. PPP has a 600 B receive buffer.
- **Timeout and recovery.** Every state returns to idle on its own time-out. A host that disappears leaves nothing
  open: the M17 TNC also disarms host TX after 30 s without a valid KISS frame.
- **No unintended PTT.** Only the M17 TNC, of these four, can ask for an M17 transmission. It gets bytes only in a TNC
  session, and even then nothing transmits until the operator confirms arming on the radio's keypad. The central TX
  gate, band limits, TOT and the 10.5 s host-stream limit still apply. CPS, PPP or Debug Link bytes never reach it
  (tested below). The RadioFoundry front-panel page has its own PTT, which is restricted; see `WEB_CONTROL.md`.
- **Safe start and shutdown.** Power-on is idle, and the M17 TNC starts disarmed. When the port closes or the cable is
  pulled, each session ends at its time-out.

## Tests (host, simulated serial port)

`tests/host/hostlinkModeTest.c` (overlay 0002) runs RadioFoundry's **real** host-link task, with the DM32's
configuration (UART host port, PPP, IP gateway, M17 KISS, no hotspot), against a scripted serial port and fake
protocol ends. 419 checks, also clean under ASan and UBSan:

- Each protocol opens from idle, and its bytes reach only it.
- A CPS request inside a TNC session is TNC data. A KISS frame inside a CPS session is CPS data. `0x7E` inside a CPS
  session does not start PPP.
- PPP ends when a frame starts with `0xC0`, and those bytes go to the TNC at once. PPP also ends on Terminate, and CPS
  can then take the port.
- Debug Link frames between KISS frames go to the Debug Link and do not end the TNC session. `0xA5` inside a KISS frame
  is KISS payload, even when it arrives in a separate chunk.
- Line noise opens nothing: a lone `0xC0`, `0xC0` followed by junk, or binary bytes on an idle port are counted as
  noise. A `0xC0` held across chunks, followed in time by a command byte, opens the TNC and delivers both bytes.
- A fuzz run of 200 rounds and 252,000 bytes, biased towards every protocol's start bytes: no crash, never an impossible
  state, and every round returns to idle after the time-outs.

The fake PPP stands for the documented behaviour of `core/net/ppp.c`, which has its own tests (`pppTest`: 434,795
checks, including 3,000 fuzzed sessions). It is all host simulation; on the radio, the same selection has not yet been
exercised with a real CH340 cable (hardware gate HW5 in `docs/release/READINESS_MATRIX.md`).
