# Channel management and kept preferences (FP2)

Status: HOST and SIMULATION tested, profile built. **Not run on a radio.** Switches: `CONFIG_M17LINK_CHMGMT` (overlay
1720) and `CONFIG_M17LINK_PREFS` (overlay 1721), both on in `m17link-preview-rc2-fp2` only.

## Channels and zones

| Task | Where | Source |
|---|---|---|
| Delete a channel | Channel editor > Delete channel | new (`core/m17link/m17link_chdel.c`) |
| Duplicate | Channel editor > Save as new channel, or a zone's Copy here | RadioFoundry |
| Reorder | A zone's channel options > Move up / Move down | RadioFoundry |
| Zone membership | The editor's zones screen, Add channel, Remove from zone | RadioFoundry |

Reordering changes a channel's place in a zone. Channel numbers never change.

## Delete

Delete asks first, with "No" selected, and names the zones that hold the channel. It takes the number out of every zone,
then deletes the channel. It is refused:

| Refused when | Why |
|---|---|
| The channel is tuned, stored as the current channel, or dual watch's other channel | no unintended TX channel |
| No other readable channel would remain in any zone | the radio keeps a usable channel |
| The channel set is built in, or another firmware's | never edited here |
| Transmitting, scanning, or a storage write is pending | |

Every write is journaled, so each step survives a power cut. The sequence is not atomic: a cut can leave the channel in
fewer zones, but never a zone that names a deleted channel. One delete can rewrite several flash sectors.

## Kept preferences

One record (version 3, `m17l_settings.h`) in the codeplug's journaled settings area, key `0x7D17`. It is written
3 seconds after the last change, not while transmitting, and only if it differs.

| Kept | Off or empty after every start |
|---|---|
| Gateway callsign | Location sharing |
| Reporting policy and intervals | Sharing confirmation (TX arming) |
| Telemetry format | Battery sharing |
| Device telemetry choice and interval | Sending receipts |
| "Ask for receipts", message route | Remote TX |
| Hebrew keypad layout, final letters, notification style | |

The kept Device telemetry choice sends nothing while sharing is Off. The record has no field for anything in the right column. A damaged record gives the defaults and is replaced at the
next change. A record from newer firmware is left alone.

## Limits

- A change made less than 3 seconds before power-off is lost.
- Restoring a codeplug (qdmr or CPS) can remove the record.
- A damaged settings area is not rewritten: preferences are then not kept.
- Not verified on hardware: power cuts on the real flash, UI and storage task stack use, delete on a real codeplug.

**Back up the codeplug before the first delete on a radio.**
