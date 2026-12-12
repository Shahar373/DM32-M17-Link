# M17 in the firmware

Upstream's PR 1593 provides `core/m17/*` and `core/radio/radio_m17*`. M17Link Core (this repository's `core/`) is
**not** linked into the firmware. It is the independent reference decoder used to check the radio's transmissions over
the SDR path, so the two implementations stay independent of each other.
