<!-- SPDX-License-Identifier: MIT -->
# Wireless firmware update: feasibility only (nothing implemented)

**Not recommended for FP3.1.**

* **No receiver for it.** Writing is done by the boot ROM over the cable after a power-on. An update over the air needs
  new code in the radio that receives, stores and applies an image: a bootloader change, and the bootloader is exactly
  what keeps recovery possible today.
* **Staging space.** The application area is 901,120 bytes and FP3 RC1 uses 764,152. A second copy does not fit in the
  1 MiB program flash; data flash has user data and no verified write path.
* **Airtime.** M17 packet mode carries at most about 824 bytes per packet at 9600 bit/s gross; after coding the useful
  rate is a few hundred bytes per second at best. 764 kB is on the order of an hour of almost continuous transmission
  per radio, without retransmissions. This is arithmetic, not a measurement.
* **Regulation and security.** Long automatic transmissions, and a firmware image with private codec dependencies, on
  an open band; signatures cannot be hidden by encryption there. Licence conditions would need review.
* **Power.** A power or signal loss mid-apply without the boot ROM path bricks the unit.

Possible later: wireless **notification** that an update exists, with the write still over USB.
