# Phase 17A: the M17 standard and encryption

Primary source: **M17 Protocol Specification, Part I: Air Interface, version 2.2.0 (9 December 2026)**, authors
N1ADJ and SP5WWP, published as https://spec.m17project.org/files/M17_spec.pdf (the page https://spec.m17project.org/
embeds it); LaTeX source `M17_spec.tex` in https://github.com/M17-Project/M17_spec (branch `main`; no GitHub
releases; versions exist only in the revision history). Read 2026-12-15. Section numbers below are from 2.2.0.
This repository's code cites the spec as "3.1.2" for the packet-discard rule (`core/src/m17_rx.c:362`).

No packet layout, integration patch or transmission procedure is proposed here.

## 1. Relevant revision history

| Version | Date | Change relevant here |
|---|---|---|
| 2.0.7 | 3 Oct 2026 | Clarified scrambling details |
| 2.0.8 | 3 Oct 2026 | "Fixed contradiction in the AES CTR description" |
| 2.1.0 | 18 Nov 2026 | New stream hash (SHA-256) and Authentication Frame for signatures |
| 2.1.1 | 19 Nov 2026 | TYPE and META defined once for both modes; META data allowed in packet mode |
| 2.2.0 | 9 Dec 2026 | Receiver behaviour for reserved TYPE values; rules on unsupported encryption (below) |

The spec changed several times in the last three months. Any design must cite the exact version.

## 2. Terminology and LSF TYPE (§3.1.2, Tables 3.2-3.7)

| Bits | Field |
|---|---|
| 0 | Packet (0) / Stream (1) |
| 1-2 | Data type: 01 data, 10 voice, 11 voice+data |
| 3-4 | **Encryption type**: 00 none, 01 scrambler, 10 AES, 11 other/reserved |
| 5-6 | Encryption subtype: scrambler 8/16/24-bit; AES 128/192/256; with type none = META type (text, GNSS, extended callsign) |
| 7-10 | CAN |
| 11 | Signed stream |

"When the Encryption Type is Scrambler or AES, the META field is not parsed as a META type."

## 3. What the standard offers and does not offer

| Capability | In M17 2.2.0 | Note |
|---|---|---|
| AES-CTR, 128/192/256-bit keys | **Stream mode only** (§3.2.2) | Counter block = 32-bit timestamp (s since 2020-01-01) ‖ 80 random bits "re-generated per transmission" ‖ 16-bit frame number; the 112-bit nonce travels in META; only the 16-byte stream payload is encrypted |
| Packet-mode encryption | **Not defined.** "Packet Mode does not support encryption or signatures" (§3.3.1) | |
| Receiver rule for packets | "A receiver **shall discard** a Packet Mode transmission whose Encryption Type is not None" (§3.1.2, 2.2.0) | This repository already does that (`m17_rx.c:359-364`) |
| Receiver rule for unsupported stream encryption | Shall not deliver it as if unencrypted; relays may forward unchanged but shall not change the type | |
| Scrambler | 8/16/24-bit LFSR XOR, seed = key | At most 24 bits of key, restarted each transmission: not confidentiality in a cryptographic sense (Phase 17A assessment; the spec makes no security claim) |
| Integrity / authentication | Not from AES: "In CTR mode, AES encryption is malleable… recipients… must not trust that the data is authentic"; ECDSA P-256 stream signatures (§3.2.5) are the spec's answer, and they do not cover the LSF | Signatures out of the owner's scope |
| Replay | Timestamp window (300 s recommended) with a trusted time source; otherwise "cannot detect a replay" | Out of scope |
| Legality statement | "Encryption is optional. The use of it may be restricted within some radio services and countries, and should only be used if legally permissible." | |
| Reference implementations | libm17: "no support for any encryption"; M17_Implementations: AES and scrambler for **streams**, ECDSA signatures (2.1.0 digest) | OpenRTX: not verified |

## 4. Protocol-level versus application-level encryption

| | M17 protocol-level AES | Application-level confidentiality (the owner's scope) |
|---|---|---|
| Covers | Stream payload (voice / voice+data) | Chosen application fields (text body, location body) |
| Signalled by | LSF encryption bits ≠ 0 | Something inside the payload; LSF encryption bits stay **0** |
| Packet mode | Not allowed: receivers discard | Possible only with the LSF saying "no encryption" |
| Interoperability | With other M17 AES implementations, if keys and nonce format match | None with third-party equipment (not required) |
| Effect on today's safety checks | Collides with the TNC's refusal of encryption bits and the SDR's rejection | Leaves both untouched |
| META field | Consumed by the nonce: no META GNSS/text with AES | Unaffected (but META GNSS must not carry a protected position) |

## 5. Compatibility implications (conceptual)

1. **The owner's content (text, location) travels today in packets (SMS 0x05, VD RAW 0x00) and in 1600 VD slots.**
   M17's own AES cannot cover packets at all, and using it on streams would consume META and set bits the project's
   TX rules refuse. **M17 protocol-level AES is therefore not a fit for the stated objective.** Application-level
   protection inside payloads, with the LSF left at "no encryption", is the only route consistent with 2.2.0.
2. **Standard SMS (0x05) cannot carry ciphertext.** The spec defines SMS as a null-terminated UTF-8 string;
   ciphertext is arbitrary bytes. Protected text would have to use RAW (0x00) / a VD message type. Third-party M17
   radios would see an unknown RAW packet (as they already do for VD), not an SMS. This changes what a non-M17Link
   receiver displays.
3. **Whether hiding content inside an "unencrypted" LSF is acceptable** is a regulatory question, not a protocol
   one: the LSF saying "none" while content is enciphered could be seen as concealing encryption. See
   REGULATORY_REVIEW §5 (question Q-REG-4).
4. **Versioning.** A protected-content format needs a version field and must be refused cleanly by older M17Link
   firmware (as VD already ignores other versions).
5. The spec's own AES nonce construction (timestamp + per-transmission random bits) relies on a time source and an
   RNG, neither of which is confirmed on the DM-32UV; Phase 17A's counter approach (KEY_MANAGEMENT_REVIEW §4) avoids
   both.
