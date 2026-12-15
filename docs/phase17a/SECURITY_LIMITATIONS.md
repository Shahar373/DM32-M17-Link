# Phase 17A: security limitations of the confirmed scope

Defensive and conceptual. No attack was built or run against any system. Severity is for the stated objective
(confidentiality of text and location content over the radio link): **Critical** = defeats the objective;
**High** = defeats it under plausible conditions; **Medium** = weakens it or creates a related harm; **Low**.

"Conflicts with the objective?" = does this risk, when it happens, break confidentiality itself.

## 1. Conditions that invalidate the confidentiality objective

Any one of these makes the protected content readable by an outsider. Every design must prevent each one:

1. **Counter reuse** under the network key (L7, L8, L9, L10).
2. **Key disclosure** from any device, backup, file, screen, log or person (L1, L2, L6, L11-L14).
3. **A plaintext copy leaving the trusted boundary**, e.g. forwarded to Telegram or exported (L15).
4. **Fallback to cleartext** without the sender noticing (a message sent unprotected because the key was missing).
5. **A defective or misused cipher implementation** (wrong counter convention, unwiped buffers; L16).

## 2. Risk table

| ID | Risk | Plain explanation | Consequence | Severity | Conflicts with objective? | Owner decision? | Independent review? |
|---|---|---|---|---|---|---|---|
| L1 | Shared-key compromise | One key protects everyone. Whoever gets it reads all and can write as anyone | All past recordings and all future traffic readable until every device is re-keyed | Critical | Yes | Yes: accept the single-key model knowingly | Yes |
| L2 | Loss of one authorized device | A lost or stolen radio carries the key in readable flash and RAM (L6) | Same as L1. The network must be re-keyed after any loss | Critical | Yes | Yes: a re-key procedure is mandatory | Yes |
| L3 | Recorded traffic after compromise | Anyone can record the channel today (an SDR costs little) and decrypt later | No forward secrecy: compromise is retroactive | High | Yes | Yes: accept, or shorten key lifetimes | – |
| L4 | No sender authentication | The callsign in the LSF is not protected; any key holder can send as any callsign | Forged messages and forged positions from inside the network | High (for trust in content), not confidentiality | No | Yes (accepted out of scope; UI must not imply authenticity) | Yes |
| L5 | No integrity | CTR is malleable: flipping ciphertext bits flips plaintext bits; the CRC can be fixed up | An outsider **without the key** can shift a reported position or alter known text predictably | High | No (content is not read, but it is changed) | Yes: D1 (CTR vs AEAD) | Yes |
| L5b | No replay protection | A recording replays and decrypts normally | Old positions or messages shown as new | Medium | No | Accepted out of scope; UI should show receive time and not claim freshness | – |
| L6 | Physical access to a radio | No readout protection, no secure element, unauthenticated DebugLink `READ_MEM` of all RAM over the programming cable, external flash chip | Minutes with the radio and a cable yield the key | Critical | Yes | Yes: accept that custody of every radio is the key's only protection | Yes |
| L7 | Incorrect counter handling | Any design or coding slip that repeats a counter block | Two-time pad; text and positions recoverable from two ciphertexts | Critical | Yes | – | Yes |
| L8 | Device restarts | Messages live in RAM; a counter in RAM restarts at 0 | Reuse on every boot unless the counter is persisted (or reserved ahead, as RF's DMR AES does) | Critical | Yes | Yes: approve persistent counter storage (IR-17A-03) | Yes |
| L9 | Configuration restoration | Restoring a settings/codeplug backup rewinds a persisted counter | Reuse of counters used since the backup. RF documents the same hazard for DMR AES (`dmr-voice.md` §5.1.1) | High | Yes | Yes: rule "restore ⇒ re-key", or never back up counter state | Yes |
| L10 | Backup duplication / cloning | Copying one radio's configuration to another copies its sender identity and counter | Two radios share a counter space | High | Yes | Yes | Yes |
| L11 | Diagnostics | DebugLink views, crash records, `view` sections, Studio's diagnostics ZIP, screenshots | Key or plaintext in a file sent for support | High | Yes | – | Yes (audit every path) |
| L12 | Log files | Gateway, SDR session logs (`events.jsonl`, `messages.csv`), Home Station audit | Decrypted content stored in clear (by design today) | Medium (content), Critical if the key is logged | Content: no (out of scope); key: yes | Yes: accept cleartext logs on trusted hosts | – |
| L13 | Crash reports | A crash during encryption can leave key or plaintext in the crash record or a core dump on the host | Key or content in a report | Medium | Yes if key | – | Yes |
| L14 | Exposure at authorized endpoints | Studio PC, Home Station Pi, SDR PC hold the key and plaintext; malware or a stolen SD card exposes both | Key compromise via the weakest host | High | Yes | Yes: which hosts may hold the key | Yes |
| L15 | Telegram and exports | The SDR notifier and the gateway forward text to Telegram servers (not end-to-end); exports write CSV/JSON | Content leaves the trusted boundary in clear | High (for content routed there) | Yes for that content | **Yes**: D6, should protected content ever be forwarded? | – |
| L16 | Implementation defects | Wrong counter width, buffers not wiped, ciphertext treated as text (SMS 0x05) | Reuse, leaks, crashes | High | Possibly | – | Yes |
| L17 | Metadata visibility | LSF source, destination, CAN, type, timing, length; VD header fields outside the encrypted part; LSF META GNSS if used | Traffic analysis: who, when, how often, roughly where (by direction finding) | Medium | No (by scope) | Yes: accept; never put location in LSF META when protection is on | – |
| L18 | Length leakage | CTR preserves length | Text length; location vs text distinguishable by size | Low-Medium | Partly | Optional padding (design) | – |
| L19 | Silent fallback to cleartext | Key missing or disabled, message still sent | User believes content was protected | High | Yes | UI rule: protected sending never falls back silently | – |
| L20 | Wrong key looks like noise | No wrong-key detection in CTR | Garbled text shown, or valid-looking garbage positions | Medium | No | UI wording (UX_CONCEPTS) | – |
| L21 | Timing side channel | Table-based AES from cached flash | Key leakage to a local measuring attacker | Low (physical attacker can read the key anyway, L6) | Yes in principle | Library choice | Yes |
| L22 | Regulatory | Encryption on amateur bands is not permitted in Israel per available evidence | Unlawful operation | High (legal) | – | **Yes** | Legal review |

## 3. Limitations of confidentiality-only protection (summary)

AES-256-CTR with one shared key, as scoped, gives **"outsiders who never had the key and never touched a device
cannot read text and position contents"**. It does not give trust in what a message says, who sent it, or when.
Because every radio holds the same key in readable form, the security of the whole network equals the physical
security of its least-guarded radio and host. The two decisive engineering problems are counter uniqueness without a
random source and key custody without secure storage; both are solvable only partly, and both need an owner
decision on residual risk.

## 4. Objection (raised as required)

The evidence supports one objection to the scope as given: **L5 (integrity) is cheap to fix and expensive to
leave.** For location reports, malleability lets an outsider move a reported position without the key. A MAC
(e.g. AES-CMAC, SP 800-38B, ≈ 276 B on ck803s per `FUTURE_FEATURE_BUDGET.md` H1) or an AEAD mode costs a few hundred
bytes of code and 8-16 bytes per message. Adding it would also give reliable wrong-key detection. This is not a
change to the owner's decisions; it is decision D1 for the owner.
