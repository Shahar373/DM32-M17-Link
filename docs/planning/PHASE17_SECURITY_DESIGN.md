# Phase 17: message security and key management — design

**Status: DESIGN ONLY.** Nothing here is implemented, and no key exists in the repository. Phase 16 does not enable
encryption, and nothing may enable it by default. This document records requirements and options so that a later
phase can start from an agreed basis.

## 1. Legal constraint first

Amateur-radio rules in many countries, including Israel, the US (FCC §97.113(a)(4)) and much of Europe, forbid
messages encoded "for the purpose of obscuring their meaning". Authentication without secrecy (a signature) is
generally treated differently from encryption, but rules vary. **Before any code:** a written legal review per
target country and band. Its outcome decides which of the modes below may exist at all, and on which bands
(for example, encryption only on a licence-free or commercial channel, never on amateur bands).

## 2. Goals and non-goals

| Goal | Notes |
|---|---|
| G1 Authenticity of gateway commands | A Telegram or web user cannot make the radio transmit without an authorization the radio can verify |
| G2 Integrity of stored messages and backups | Tamper evidence for the Home Station / gateway databases and exports |
| G3 Optional confidentiality where legal | Per channel, off by default, visibly marked on the radio |
| G4 Recoverable key management for one operator | Loss of a phone or Pi must not lock the operator out |
| Non-goal | Anonymity; protection against an attacker with physical access to an unlocked radio; any "rolling code" or proprietary scheme |

## 3. Threat model (summary)

| Asset | Threat | Today's mitigation (Phase 16) | Phase 17 option |
|---|---|---|---|
| Radio TX | Remote trigger via a stolen gateway token | TX needs explicit authorization; token expiry; loopback bind | Signed authorization (Ed25519) checked on the radio |
| Messages over the air | Eavesdropping | None (cleartext M17, as the band rules require) | Confidentiality only where legal (§1) |
| Gateway / Home Station DB | Theft of the Pi's SD card | Files 0600, no secrets in the DB except hashed tokens | Encrypted backups (age / libsodium secretbox) with an offline recovery key |
| Telegram bot token | Leak | 0600 file, redacted in logs and diagnostics | Unchanged; rotate procedure documented |
| Location | Tracking | Off after reboot, coarse, export confirmation | Unchanged |

## 4. Cryptography choices (only vetted primitives)

- **Library:** libsodium (C, radio and host) or Monocypher for the MCU if flash is too tight; `PyNaCl`
  (libsodium) on the host. No home-made primitives, no unauthenticated modes, no ECB/CBC without MAC.
- **Signatures:** Ed25519. **AEAD:** XChaCha20-Poly1305 (24-byte nonce, so random nonces are safe). **KDF:**
  Argon2id for passphrases on the host; HKDF-SHA-256 to derive per-purpose keys.
- **Over the air:** an M17 packet has little room. A truncated MAC must be analyzed before use (a 64-bit tag is the
  lowest acceptable). Frame counter plus sender ID as the nonce input, never reused; replay window on the receiver.
- **Flash budget:** measure first. Monocypher's Ed25519 verify needs on the order of 10 KB of code (to be measured); lean has 258,600 B of flash
  and 46,824 B of RAM free (Phase 16 measurement), but stack depth in the UI task (416 B free) means crypto must run
  in a task with its own stack.

## 5. Key management

| Key | Where | Generation | Backup / recovery | Rotation |
|---|---|---|---|---|
| Operator signing key (Ed25519) | host (Studio / gateway), passphrase-protected | on the host, never in the repository | printed recovery code (BIP-39-style words) kept offline | on suspicion; the radio holds up to 2 trusted public keys during a change-over |
| Radio's trusted public keys | radio settings (CPS-written) | – | re-written with the CPS | CPS |
| Backup encryption key | derived from the recovery passphrase | Argon2id | the passphrase | new backups only |
| Channel keys (only if §1 allows) | radio + host | random 256-bit | CPS export, encrypted | per channel, dated |

No key is ever: committed, logged, put in a diagnostics export, sent over Telegram, or derived from a callsign.

## 6. Verification plan (for Phase 17, not done)

1. Known-answer tests from the libraries' own vectors, on host and in the firmware unit-test harness.
2. Fuzzing of the packet parser with a truncated or forged MAC.
3. Replay, reordering and counter-reset tests in the gateway simulator.
4. Flash/RAM/stack measurement with the Phase 16 tools; the stack gate must stay green.
5. External review before any on-air use.

## 7. Open decisions for the owner

- Which bands and countries (depends on §1).
- Whether G1 (signed TX authorization) is worth its flash cost in `m17link-lean`.
- Whether backups should be encrypted by default on the Pi.
