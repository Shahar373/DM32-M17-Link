<!-- SPDX-License-Identifier: MIT -->
# Phase 10 previews: M17Link Gateway dashboard and Studio voice tab

> **SIMULATION.** Every screenshot comes from the offline demo (`python3 -m m17link_gateway demo --scenario`):
> virtual radios (`peer_sim`), a mock Telegram and synthetic voice. No radio, no RF and no real Telegram were
> involved. Every page carries a SIMULATION badge.

Taken with Playwright (Chromium) at 1360×900 (desktop) and 390×844 (mobile), device scale 1, with no console
errors. The demo was seeded through the REST API:

- Hebrew and English messages;
- two synthetic voice messages (Codec 2 3200 and 1600);
- a file transfer;
- two quick reply profiles.

The simulated radio operator then confirmed Host TX.

| Page | English | Hebrew (RTL) | Hebrew, mobile |
|---|---|---|---|
| Overview | [en-overview](en-overview.png) | [he-overview](he-overview.png) | [he-mobile-overview](he-mobile-overview.png) |
| Conversations (Hebrew messages) | [en-conversations](en-conversations.png) | [he-conversations](he-conversations.png) | [he-mobile-conversations](he-mobile-conversations.png) |
| Contacts | [en-contacts](en-contacts.png) | [he-contacts](he-contacts.png) | |
| Devices | [en-devices](en-devices.png) | [he-devices](he-devices.png) | |
| Link Quality | [en-link](en-link.png) | [he-link](he-link.png) | |
| Transfer Center | [en-transfers](en-transfers.png) | [he-transfers](he-transfers.png) | [he-mobile-transfers](he-mobile-transfers.png) |
| Voice | [en-voice](en-voice.png) | [he-voice](he-voice.png) | [he-mobile-voice](he-mobile-voice.png) |
| Queue | [en-queue](en-queue.png) | [he-queue](he-queue.png) | [he-mobile-queue](he-mobile-queue.png) |
| Radio Health | [en-radio](en-radio.png) | [he-radio](he-radio.png) | |
| Gateway Health | [en-health](en-health.png) | [he-health](he-health.png) | |
| Telegram (mock) | [en-telegram](en-telegram.png) | [he-telegram](he-telegram.png) | |
| Event Log | [en-events](en-events.png) | [he-events](he-events.png) | |
| Settings, with the quick reply profile manager | [en-settings](en-settings.png) | [he-settings](he-settings.png) | [he-mobile-settings](he-mobile-settings.png) |

Studio (desktop application), Messenger → Voice messages, with a synthetic 10 s Codec 2 3200 message:
[studio-voice](studio-voice.png).

Taking these screenshots found three right-to-left defects, which were fixed before these were taken:

- the configuration JSON on Settings was laid out right to left;
- a quick reply made only of Latin text jumped outside its card;
- Hebrew values in key/value rows were aligned at the far edge.

Taking them also showed that, in the interactive demo, a simulated station acknowledged a file only if it had sent
one itself. That was a simulation defect, now fixed.
