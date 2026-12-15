# Phase 17A: key management requirements (conceptual)

Model: **one shared network key, administered from Studio** (R5, R6). Nothing is implemented; no key was generated.
References: NIST SP 800-57 Part 1 Rev. 5 (key lifecycle, cryptoperiods), SP 800-38A (counter uniqueness).

## 1. Three different things to protect

| Asset | What protects it in the confirmed scope | Status |
|---|---|---|
| **Transmitted content** (on air) | AES-256-CTR under the network key | The objective |
| **The key** (at rest and in use) | Only physical custody of radios and hosts; file permissions on hosts | Weak on the radio (below) |
| **Message history** (radio RAM, Pi/PC databases, logs, Telegram) | Access control only; no encryption (owner: out of scope) | Unchanged from today |

Protecting transmitted content does not protect history, and protecting history would not protect the key. The
owner does not require history encryption. The key, however, must be protected regardless, because its disclosure
undoes the transmitted-content protection for all time (no forward secrecy).

## 2. Can key storage be sufficiently protected?

| Location | Protection available | Assessment |
|---|---|---|
| Radio data flash (settings / codeplug record) | None: external SPI NOR, readable in full with the cable or a clip; RF stores DMR traffic keys the same way | **Not protectable against physical access** |
| Radio RAM | DebugLink `READ_MEM` reads all main SRAM over UART0, unauthenticated; JTAG pins present | **Not protectable** while the DebugLink is built in |
| Program flash (key compiled in) | Readable the same way; also puts the key in every image file | **Never acceptable** |
| Wrapping the key with a device key | No secret device key exists (no secure element, eFuse undocumented) | Not available |
| Studio PC | OS file permissions; optional passphrase-protected file (Argon2id/scrypt + AEAD on the host side) | Protectable to the level of the PC's security |
| Home Station Pi | 0600 file owned by the service user (existing pattern for the Telegram token); SD card is readable if stolen | Same as the Telegram token today |

**Conclusion:** on the DM-32UV the key cannot be sufficiently protected against anyone who has the radio in hand.
Partial mitigations (all need owner decisions and later design):
1. A build profile without the DebugLink, or with `READ_MEM` excluding the key's RAM (IR-17A-06). Does not stop a
   flash readout.
2. Key held only in RAM and re-loaded from Studio after each power-on. Removes the flash copy, costs convenience,
   and still leaves the DebugLink path.
3. Procedural: any lost, stolen, repaired or sold radio ⇒ re-key the whole network.

## 3. Requirements by topic

| Topic | Requirement (conceptual) |
|---|---|
| Administrative ownership | One named administrator (the owner) generates and holds the network key. Studio is the only tool that creates or exports it |
| Generation | On the Studio host from the OS CSPRNG (`secrets` / `os.urandom`), never from a passphrase, callsign, date or the radio |
| Device enrollment | An explicit, local, cabled action per radio, confirmed on the radio's own keys (as TX arming is today). No over-the-air enrollment (out of scope) |
| Provisioning path | Does not exist today: Studio cannot write to a radio (`cps.write_to_radio` refuses). Needs a new write-only command (e.g. a KISS/DebugLink opcode or a CPS record) that never reads the key back (IR-17A-05) |
| Key confidentiality | Never in: the repository, logs, diagnostics ZIPs, crash reports, screenshots, Telegram, codeplug exports, QR codes on screen, clipboard history. Displayed only as a label and a non-secret check value (to be designed; see OPEN_QUESTIONS Q9) |
| Accidental disclosure | Studio shows the key bytes never; export requires an explicit confirmation, a passphrase and a file the user names; files are written 0600 |
| Operator access | Operators can see "protected / not protected / no key" and the key label. They cannot read or copy the key from the radio menu |
| Key replacement (rotation) | New key with a new key ID; radios hold at most "current" (+ optionally "previous, receive only" during change-over); counters restart only with a new key. Cryptoperiod: to be set by the owner (SP 800-57 gives guidance, not a number for this use) |
| Recovery after device loss | Mandatory network re-key; the lost device's sender ID retired |
| Backup implications | Studio's key backup is separate from codeplug backups; codeplug and settings backups must **not** contain the key or counter state, or restoring them must force a re-key (L9) |
| Key lifecycle | Generate → distribute (cable) → active → retire (receive-only) → destroy (wipe on radios and hosts; delete Studio files) |
| Device retirement | Wipe the key record and counter; confirm by a status read that reports "no key" (not by reading the key) |
| Configuration compatibility | A radio without the feature, or without a key, keeps working unprotected; protected messages show as "protected content" without decryption |
| Physical storage limits | One 32-byte key + key ID + counter reservation fit in the existing settings record pattern (≈ 48 B). Write endurance: reservation scheme (RF's `aes_mi_res` pattern) limits flash writes |
| Diagnostic exposure | Every DebugLink view, crash record and Studio export to be audited for key and plaintext (IR-17A-06) |

## 4. Counter state is key-adjacent

Counter state is not secret, but it is as safety-critical as the key: losing or rewinding it breaks
confidentiality. Its rules therefore belong to key management:

- Sender-unique prefix per device (e.g. derived from the flash unique ID or assigned by Studio at enrollment, never
  the callsign alone, which can be shared or changed).
- Persisted reservation ahead of use (write "next reservation end" before using it; after reboot continue from the
  saved end, never from RAM). RF's DMR AES already does this (`settings_t.aes_mi_res`).
- On any restore, clone or factory reset: the device must refuse protected TX until re-keyed or re-enrolled with a
  new sender prefix.
- Hosts that transmit (Studio via the gateway) need their own prefixes and the same persistence.
