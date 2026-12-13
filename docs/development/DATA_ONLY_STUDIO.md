# Studio — DATA ONLY tab (Phase 8.2)

Where: **M17Link Studio > Messenger > DATA ONLY**, next to Conversations and Protocol tools. No separate application.
Screenshot (SIMULATION): `docs/ui-ux/screens/studio/data_only_simulation.png`.

```powershell
$env:PYTHONPATH = "$PWD\host\sdk\python;$PWD\studio"
py -3 -m m17link_studio
```

## Architecture

```
DataOnlyView (Qt main thread)      commands (non-blocking)     DataOnlySession worker thread
  buttons, forms, tables  ───────────────────────────────────▶  KissClient + DataOnly bearer (SDK, unchanged)
  refresh() every 250 ms  ◀── Qt signal (queued) ── on_event ──  state machine, status polling, RX queue
                          ◀── snapshot() under a lock ────────   SimOptions → peer_sim: two virtual radios
```

- The view never calls the SDK. Every radio operation (open, GET_INFO, GET_STATUS, ARM request, submit, ABORT,
  close) runs on the session's worker; results come back as events marshalled onto the GUI thread.
- Port ownership: the session claims the target in `m17link.ports.REGISTRY` before any I/O; Conversations does the
  same. A second owner gets "COM4 is in use by Conversations. Disconnect it there first." Simulation needs no claim.
- Payloads: `m17link.payloads.make(kind, value)` for text, Hebrew, text file, binary file, HEX, JSON (validated and
  minified), CSV (validated). All kinds go through the same DATA ONLY datagram; the kind is local metadata.

## Controls

| Group | Controls |
|---|---|
| Connection | link (simulation / COMx / tcp:HOST:PORT), Refresh ports, own callsign, CAN (receive filter = radio channel CAN), Connect/Disconnect, Request Host TX; status, firmware/profile/max TX, capabilities, TX armed, TX inhibit ("not reported by this firmware" until CR-004), link health, connected for, last error |
| Send | destination (editable, recent destinations and saved contacts, validated live; `@ALL` asks for confirmation), payload type, text editor (RTL alignment when the first strong character is Hebrew), Load file, capacity line (size, maximum 3836, remaining, frames, estimated air time and throughput), Send, Cancel, Clear, Preview |
| Current transfer | state (colour), progress (bytes written to the radio), transfer ID, payload/frames, bytes and frames submitted, estimated vs measured air time and throughput, CRC-16, manual retries, milestones with times, radio counter deltas, error and warnings; Retry manually, Export transfer log |
| Received | table (time, from, kind, bytes, CRC, preview), text view (RTL aware), Save received (never overwrites), Copy text, Open output folder, rejected count |
| Transfers | history of this session |
| SIMULATION controls (simulation only) | confirm Host TX on the simulated radio, peer sends a Hebrew message, busy channel 3 s, unplug cable, TX inhibit, restart peer, frame loss/corrupt/duplicate %, seed |

## State machine

| State | Entered when | Leaves to |
|---|---|---|
| PREPARING | `send()` validated the payload (accepted) | QUEUED |
| QUEUED | record created; worker picks it up | WAITING_FOR_AUTHORIZATION, TRANSMITTING, FAILED |
| WAITING_FOR_AUTHORIZATION | radio says not armed | TRANSMITTING when the operator confirms on the radio; TIMEOUT after 60 s; CANCELLED |
| TRANSMITTING | handed to the SDK bearer (`sdk_submitted`) | drain when every frame is written (`radio_submitted`) |
| SUBMITTED | radio reported the burst over: `tx_bursts` +1, no refusal/underrun/drop/violation (`radio_completed`) | final in v1 |
| AWAITING_ACK / DELIVERED | only with a receipt layer; never in DATA ONLY v1 | — |
| FAILED | radio refused, busy, stream error, link lost, bearer error | Retry manually creates a new transfer |
| CANCELLED | user Cancel (ABORT sent to the radio), disconnect, shutdown | — |
| TIMEOUT | authorization not given, air time + 5 s exceeded, radio still streaming after drain | — |

Five milestones are recorded separately with timestamps: `accepted`, `sdk_submitted`, `radio_submitted`,
`radio_completed`, `remote_confirmed` (never set by v1).

## Rules kept

No automatic live transmission, retransmission, arming or mode fallback; Send is disabled while a transfer is active
(no duplicate send); `@ALL` needs explicit confirmation; files are saved with exclusive create and unique names;
closing Studio cancels the transfer, sends ABORT, closes the port and stops the worker (< 3 s in tests).

## Estimated vs measured

Estimated values come from the frame count: `frames = ceil((n + 4) / 16)`, air time `0.08 + frames × 0.04 s`.
Measured values are timed on the PC from SDK submission until a status reading shows the burst over; they include the
250 ms status-poll interval, so short transfers read slower than they are.
