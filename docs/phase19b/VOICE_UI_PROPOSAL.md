<!-- SPDX-License-Identifier: MIT -->
# Phase 19B.6: voice messages in the Chats (UI concept)

Status: **CONCEPT, simulator only.** The screen `m17a-vconcept` exists only when `M17LINK_V2_VOICE_CONCEPT=1`, which
`messenger_sim.py` defines and no firmware profile does. It shows synthetic metadata compiled into the simulator. No
audio is captured, encoded, decoded, played, stored or sent; "Play" only moves a made-up position. The screen says so
on a warning band ("Demo without audio"). Evidence: SIMULATION (flows `19b-voice-*`, gallery 33–35).

## What it shows

| Element | Concept |
|---|---|
| Entry | Chats menu, **Voice messages (concept)**, after Classic conversation list |
| Row | microphone icon at the reading start, station, direction (received / sent), duration m:ss, age |
| Bubble side | sent on the trailing side, received on the leading side (mirrored in Hebrew) |
| Play / Stop | OK on a playable row: "Playing 0:07 of 0:12"; OK again stops |
| Incomplete | playable; marked "incomplete" (part of the recording missing) |
| Unavailable | dim, "recording unavailable"; OK gives a toast, nothing else |
| Unsupported codec | dim, "codec not supported"; OK gives a toast, nothing else |

The synthetic set: 4X1ABC received 0:12; 4Z5XYZ sent 0:07; MM9PDY incomplete 0:23; 4X5EEE unavailable; 4X1LNG
codec not supported. All callsigns are the simulator's examples.

## Integration requirements for Session 3 (audio; IR-19B-4)

| Requirement | Detail |
|---|---|
| Metadata per recording | direction, peer, duration (ms), codec (Codec 2 3200 / 1600), complete or not, and a stable id (Phase 18A `m17m_voice_t` already has these fields) |
| Play API | start(id), stop(), position(); non-blocking; callable from the UI task; refuses while transmitting or receiving |
| States the UI needs | playing, stopped, finished, failed (with a reason: codec, missing data, audio busy) |
| Codec check | a query "can this build decode codec X" so the row can say "codec not supported" before Play |
| Never transmits | playback is local audio only; no path from Play to the transmitter |
| Storage | recordings live in Phase 18A blobs (`m17m_voice_*`); the UI reads metadata only |
| Memory | the UI side costs about 1.5 KB flash and 4 B RAM (the concept's own code in the simulator); the player is Session 3's |

Nothing in this concept touches Session 3's files.
