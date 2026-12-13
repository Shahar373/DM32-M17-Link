# Future capabilities: encryption and boot logo (Phases 13 and 15)

Status: **research only.** Nothing implemented; nothing here changes TX rules.

## 1. AES-256 (Phase 13)

- Today the TNC refuses any LSF with encryption bits set (TX rule "no encryption"), and the host SDK does the same.
  Encryption on amateur bands is prohibited in most jurisdictions, including Israel's amateur licence terms; it is
  only conceivable on a non-amateur licence (e.g. a commercial/municipal channel), which is Shahar's legal decision.
- If it is ever allowed: AES-256-GCM at the application layer (inside the DATA ONLY payload or APL file), not M17's
  stream-level AES-CTR, because GCM authenticates and the DATA ONLY CRC does not protect against forgery. Overhead
  12 B nonce + 16 B tag per datagram = 2 extra DATA ONLY frames. Keys: pre-shared per group, loaded via CPS, never
  sent over the air; nonce = counter persisted per sender (needs a flash region; the storage backend is disabled).
- Firmware cost: STM32F4 has no AES hardware; a compact software AES + GHASH is ≈ 3–5 KB flash, ~0.5 KB RAM.
- Required before any work: written legal confirmation; a separate build profile; the TNC's refusal stays the default.

## 2. Boot logo (Phase 15)

- Display 240×320 (uiSim class 240x320i10x5). Full-screen RGB565 = 153,600 B — too large for the app region margin.
  Options: 1-bpp mask 9,600 B; 4-bit palette 38,400 B; RLE of a simple logo typically 2–8 KB.
- Placement: inside the application image (no bootloader change, no unverified flash region). The logo is drawn by
  the app at start, after RadioFoundry's own init; the bootloader screen is out of scope (bootloader must not change).
- Recommendation: 1-bpp or RLE logo ≤ 10 KB, a Kconfig option off by default, measured with the resource report.
