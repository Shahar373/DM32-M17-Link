# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""SDR hardware layer: the ADALM-PLUTO through pyadi-iio (pluto.py), a hardware-independent fake of the same API
with fault injection (fakeiio.py), and the half-duplex radio state machine (halfduplex.py).

Safety:

* Nothing in this package transmits unless the caller constructs ``PlutoRadio(..., allow_tx=True)`` *and* arms it
  (``arm()``) *and* calls ``transmit``. The command-line tools never do any of these. Authorisation, scheduling and
  the TX gate belong to the gateway; this layer only refuses when they are missing.
* Every open, close, fault and reconnect path leaves the transmitter idle: maximum attenuation (-89.75 dB), TX LO
  powered down where the driver exposes it, and the TX buffer destroyed. Transmission is never cyclic.
* Calibration corrections are applied exactly once, at the LO, from an explicit profile; nothing defaults to a
  correction measured on another unit (the +3600 Hz seen once on one lab Pluto is not a default).
* Nothing writes a permanent device setting (no ``fw_setenv``, no EEPROM, no calibration write-back).

Validation status: IMPLEMENTED and HOST_VERIFIED against the fake device only. No physical Pluto was used.
"""
