# Phase 17A: confidentiality boundaries of the application

Conceptual. Describes where readable content exists **today** and where it would exist under the owner's scope
(radio-link confidentiality only). No transport was changed.

## 1. Four different protections

| Protection | Protects | Against | In scope? |
|---|---|---|---|
| Radio-link confidentiality | Bytes on the air between radios / receivers holding the key | A listener without the key | **Yes (R9)** |
| End-to-end confidentiality | Content from the author's device to the reader's device, through every relay | Every intermediate system (gateway, Pi, Telegram) | No |
| Storage encryption | Content at rest (databases, exports, backups, radio flash) | Theft of a disk, SD card or radio | No |
| Application access control | Who may view data in an application | Unauthorised users of the dashboard or map | Exists today (tokens, roles, loopback) |

Radio-link confidentiality ends at every receiver that holds the key. After decryption, the content is protected only
by the access control that already exists.

## 2. Boundary diagram

```mermaid
flowchart LR
  subgraph AIR["Radio link (protected content would be encrypted here)"]
    direction LR
    R1["DM32 A<br/>key + plaintext in RAM"] -- "M17 packet / 1600 VD<br/>LSF metadata in clear" --> R2["DM32 B<br/>key + plaintext in RAM"]
  end
  R1 -. RF .-> SDR["SDR receiver PC<br/>(needs key to read)"]
  SDR --> LOGS[("Session logs<br/>events.jsonl, messages.csv<br/>PLAINTEXT")]
  SDR --> TG["Telegram cloud<br/>OUTSIDE BOUNDARY"]
  LOGS --> HS["Home Station Pi<br/>SQLite: messages, locations<br/>PLAINTEXT, token access"]
  R2 -- "KISS over cable" --> GW["Gateway<br/>SQLite queue, contacts<br/>PLAINTEXT"]
  GW --> TG
  GW --> HS
  HS --> MAP["Station Map<br/>positions (consent rules)"]
  HS --> EXP[("Exports / backups<br/>PLAINTEXT")]
  ST["Studio PC<br/>key administration"] -- "cable: key provisioning<br/>(does not exist yet)" --> R1
  ST -- "cable" --> R2
  R1 -. "DebugLink READ_MEM<br/>(cable, unauthenticated)" .-> DBG["Diagnostics<br/>RISK: key in RAM"]
```

Text version: the only segment that becomes confidential is **radio → radio** and **radio → SDR antenna**. Every box
after a decrypting receiver holds plaintext.

## 3. Component review

| Component | Holds key? | Readable content today | After the scope | Trusted? | Needs review |
|---|---|---|---|---|---|
| DM32 (sender, receiver) | Yes | RAM (messages, positions); no persistence | Same, plus key and counter in flash/RAM | Intended | Key at rest (L6), DebugLink, crash record |
| Desktop Studio | Yes (administrator) | Messenger tab, codeplug files | Key file, provisioning | Intended | Key file protection, screenshots, clipboard |
| SDR receiver (Windows/Linux PC) | Yes, if it is to read protected content | `events.jsonl`, `messages.csv`, status file | Plaintext logs after decryption | Intended (owner's own receiver) | Log content, diagnostics ZIP |
| Raspberry Pi Home Station | Yes (R8), or it reads the SDR's already-decrypted output | SQLite `messages`, `locations`, exports, backups | Unchanged: plaintext | Intended | Which of SDR/Home Station decrypts (one key copy fewer if only one does) |
| Station Map | No (receives decoded positions) | SQLite positions; history off by default for real stations | Unchanged | Intended | Consent rules still apply to decrypted positions |
| Gateway | Yes if it relays protected traffic via KISS | SQLite queue, contacts, positions | Plaintext | Intended | TX of protected content needs counter state on the host |
| Telegram | **Must not** | Forwarded text (Bot API, not end-to-end) | Forwarding protected content would leave the boundary | **Not trusted** | Owner decision D6 |
| Local databases | – | All of the above | Unchanged (no storage encryption) | Host security | – |
| Exports | – | CSV/JSON, positions only after confirmation | Unchanged | – | Mark which items came protected |
| Diagnostic logs | Must not | Redacted secrets today (Phase 12.4) | Key must be added to the redaction list | – | Audit |

## 4. Metadata that stays visible under any application-layer scheme

- LSF: source and destination callsigns, CAN, packet/stream, data type, encryption-type bits (which must stay
  "None", M17_STANDARD_REVIEW §3), META field if used (META GNSS = position in clear).
- Timing, duration, frequency, signal strength (direction finding locates the transmitter without any content).
- Payload length (CTR preserves it), therefore text length and message kind.
- Any header placed outside the encrypted part (e.g. a VD magic/type/id/flags).

## 5. GPS confidentiality specifics

- Encrypting the VD location **body** hides coordinates from outsiders but not the fact that a position was sent,
  nor the transmitter's physical location (radio direction finding).
- **LSF META GNSS** carries a position in the frame header. Under the scope it must not be used when protection is
  on; the host already decodes META GNSS from other equipment (`sdr/m17link_sdr/decoder.py:421`).
- Malleability (L5) is most harmful for positions: an outsider can shift coordinates predictably.
- Existing consent controls (sharing off after reboot; Station Map consent states and retention) remain the main
  protection after decryption. Encryption is not a substitute for consent.
