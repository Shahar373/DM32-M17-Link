# Radio Messenger

*Tools > M17 host link > Messages.* Short text between M17 radios, with no PC: inbox, sent messages with delivery
state, writing to a chosen station or everyone, quick (predefined) messages, the stations heard with their
battery/position/status reports, and the sharing/receipt settings. Host-verified only (see
[STANDALONE_APPS.md](STANDALONE_APPS.md)).

## 1. Screens

| Screen | Rows | Notes |
|---|---|---|
| Messages | Write message, Quick message, Sent (count), Stations heard, Sharing and receipts, then the inbox (newest first; "new" or age) | body: inbox and unread counts, "Kept until power-off (RAM)" |
| Message | Reply, Quick reply, Delete (sent messages: Send again, Write to this station, Delete) | sender, age, route (packet / M17 SMS / in voice), state, text |
| Write | To (Everyone or a callsign), Text (the radio's T9 editor), Send (now as a packet / with my next PTT), Ask for a receipt, Send | "Send" dims until there is text |
| Send to | Everyone (ALL), stations from the inbox and the stations heard, Type a callsign (checked as an M17 address) | |
| Quick message | 8 numbered texts (digits pick) | defaults are short operating phrases |
| Sent | each message with its state: waits for PTT, sending, sent, delivered, not sent (warning colour) | |
| Stations heard | callsign, battery volts, "pos", status code, age; OK shows the position or opens Write | |
| Sharing | Share my position (warning colour when on), Share my battery, Send receipts, Ask for receipts, New messages go | all off/defaults at power-up |

Notifications: a toast "Message from X" for VD messages; the unread count on the Messages row and on *Tools > M17 host
link*. Standard M17 SMS is also announced by RadioFoundry's own message inbox, so the Messenger does not toast it
again (it still lists it).

Screenshots: `docs/ui-ux/firmware/m17a_*.png` (uiSim, 240×320).

## 2. Sending

| Choice | On air | When |
|---|---|---|
| Plain text, no receipt, packet | standard M17 SMS (packet type 0x05) | now, after the radio core's clear-channel and TX checks |
| Text asking for a receipt, packet | VD message in a RAW packet (type 0x00) | now, same checks |
| "With my next PTT" | VD message in the 1600 data slots | during the operator's next 1600 voice transmission |

A refused send (wrong mode, no callsign, inhibit, band, busy, guard) is shown at once ("Not sent: the radio refused")
and kept in Sent, from where "Send again" retries. The radio core has one message slot: the Messenger waits for its
result before the next packet. A queued voice message is marked sent when its last slot has been handed to the codec.

Receipts: the receiving radio, if "Send receipts" is on, queues an ack that leaves with **its** next 1600 voice
transmission; the sender's entry turns *delivered* when the ack arrives. No radio keys up to send a receipt. (In uiSim
the simulated peer answers at once; real receipts arrive when the peer next talks.)

## 3. Receiving

Packets: SMS (0x05) and VD RAW (0x00) addressed to this radio or broadcast. Streams: VD slots in received 1600 voice
(the LSF gives source and destination). Duplicates (same source, id and type within 10 minutes) are filtered and
counted. Reports (battery, position, status) update *Stations heard*; they do not fill the inbox.

## 4. Storage and the DM-32UV's flash

**Today messages live in RAM and are lost at power-off** (`M17L_APPS_NO_PERSIST=1` in the firmware). The persistence
code exists and is host-tested on simulated flash only:

- `m17l_msgr_save/load`: a versioned image (settings, quick messages, inbox, sent) with a CRC-32; a corrupt or
  foreign image loads as nothing, never as garbage. In-flight messages are saved as "not sent".
- `m17l_store`: two sectors (A/B); a new image goes to the older sector, header last, so a power cut at any byte
  leaves the previous image readable. The tests cut power after every possible byte count.

Why not on the radio yet ([HARDWARE_PROFILE.md](../hardware/HARDWARE_PROFILE.md),
[RECOVERY.md](../hardware/RECOVERY.md)):

| Region | Use | Messenger may write? |
|---|---|---|
| Program flash 0x03000000–0x0300BFFF | bootloader | never |
| Program flash application / codec slot (0x0E8000+) | image, stock codec | never (XIP code) |
| Data flash 0x1000–0xC9000 | factory calibration (page at 0x0B3000) | **never** |
| Data flash 0x710000–0x711000 | calibration copy | **never** |
| Data flash codeplug and RadioFoundry's own areas | codeplug, settings, logs | only through an interface RadioFoundry owns |
| Any address that merely looks empty | unknown (stock firmware, recovery) | **no**: unused is not proven safe |

RadioFoundry's data-flash driver already refuses writes below 0x700000. A real store needs a region that RadioFoundry
allocates and documents (or a record type in its existing settings store), a check against the operator's NRF-049
backup that it is unused there, and a hardware test that power cuts behave like the simulation. Until all three exist,
the messenger stays in RAM. The two-sector store needs two erase sectors; a saved image is at most 4 KB (`IMG_MAX`).

Phase 7 added a log-structured store with wear levelling, schema migration and a foreign-data guard, plus a
RadioFoundry adapter that stays disabled: [STORAGE.md](STORAGE.md).

## 5. SDK and Studio

`m17link.vdata` builds and parses the same messages (`Message.text(...)`, `decode`, `slot_stream`, `SlotReceiver`);
Studio's *Messenger* tab encodes/decodes and shows the slot count. Neither sends: sending from a PC goes through the
KISS TNC, where the radio's TX checks and the Remote TX permission apply.

## 6. Studio as a live client (Phase 7)

`m17link.messenger.Messenger` is a host-side message client over the KISS SDK and the VD protocol, and Studio's
*Messenger → Conversations* tab is its window.

| Feature | How |
|---|---|
| Connection | `connect(transport)` for a serial port or `tcp:host:port`; `connect_simulation()` for an offline stand-in |
| Recovery | on a lost link the state becomes RECONNECTING with back-off; a message in flight becomes FAILED, never silently resent |
| Outbox | `compose()` checks the 80-byte limit and the callsign and holds up to 32 messages as DRAFT |
| Explicit send | only `submit()` (the operator's *Send selected*) moves a message to the radio; one transmission at a time |
| States | DRAFT → QUEUED → SENDING → SENT → DELIVERED, or FAILED / CANCELLED, decided from `get_status` (`tx_bursts`, `tx_refused`) and the peer's ACK |
| Incoming | SMS packets (0x05), VD RAW packets and voice+data stream slots; ACK, battery, location and status go to the contact |
| Receipts | off by default; when on, a receipt is *queued* in the outbox for the operator to send, never transmitted by itself |
| History | atomic JSON (`~/.m17link/messages.json` in Studio); a damaged file is kept aside and reported; messages caught mid-send come back QUEUED with "interrupted: submit again" |
| Progress | `progress` events while a burst is on air |

The radio-side TX rule is unchanged. *Ask radio for host TX* only asks; the operator confirms on the radio's own
keys, and the radio refuses host TX that is not armed. The client never arms itself and never resends a
FAILED message without the operator.

The simulation (`SimRadio`) plays the radio and one peer in memory. It marks itself SIMULATION in the window
and says nothing about RF. Tests: `tests/sdk/test_messenger.py`, `tests/integration/test_studio.py`.
Screenshot: `docs/ui-ux/studio/messenger_live.png`.
