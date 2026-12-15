# Phase 17A: confirmed owner requirements and what they imply

**Status: RESEARCH. Nothing is implemented.** This page records the owner's decisions as given at the start of
Phase 17A (2026-12-15) and states, without adding to them, what each one does and does not provide.

## 1. Confirmed decisions (owner)

| ID | Decision | Value |
|---|---|---|
| R1 | Algorithm | AES (FIPS 197) |
| R2 | Key length | 256 bits |
| R3 | Mode | CTR (NIST SP 800-38A §6.5) |
| R4 | Primary objective | Confidentiality of application content |
| R5 | Key model | One shared network key |
| R6 | Key administration | Desktop, through M17Link Studio |
| R7 | Protected content | Text message bodies; GPS / location report contents |
| R8 | Authorized reader | The Home Station may read application content |
| R9 | Scope of link | Radio-link confidentiality only (not end-to-end, not storage) |
| R10 | Compatibility | Existing unencrypted functionality must keep working |

## 2. Out of scope (owner)

Voice encryption; real-time PTT encryption; individual user keys; group keys; PKI; digital signatures; device
pairing; remote key distribution; per-contact or per-message encryption policy; encrypted history, databases or
backups; cryptographic sender authentication; replay protection; authentication-only modes; interoperability with
third-party encrypted M17 implementations.

## 3. What the selected mechanism provides, and what it does not

| Property | Provided by AES-256-CTR with one shared key? | Note |
|---|---|---|
| Confidentiality of protected bytes against a listener without the key | **Yes, if and only if** every counter block is unique under the key and the key stays secret | §AES256_CTR_RESEARCH 4, SECURITY_LIMITATIONS |
| Detection of modified ciphertext | **No** | CTR is malleable: a flipped ciphertext bit flips the same plaintext bit |
| Detection of a wrong or missing key at the receiver | **No** (cryptographically) | A wrong key gives random-looking bytes. A CRC or format check inside may notice garbage by chance; it is not a security check |
| Knowing which network member sent a message | **No** | Every key holder can produce valid ciphertext; the LSF callsign is not authenticated |
| Rejecting a replayed recording | **No** | Out of scope (owner) |
| Hiding who talks to whom, when, how often, how long | **No** | LSF source, destination, type, timing and length stay visible |
| Protection of past traffic after the key leaks | **No** | No forward secrecy: every recorded message becomes readable |
| Protection of content at rest (radio RAM, Pi database, Telegram, exports) | **No** | Out of scope (owner); see APPLICATION_BOUNDARIES |

## 4. Tension with existing project documents (for the owner)

- `docs/planning/PHASE17_SECURITY_DESIGN.md` §4 says: "No home-made primitives, **no unauthenticated modes**" and
  proposes XChaCha20-Poly1305. `docs/architecture/FUTURE_CAPABILITIES.md` §1 proposed AES-256-GCM for the same
  reason. The owner's R3 (CTR without authentication) contradicts that written policy. Phase 17A does not resolve it;
  it is decision D1 in [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md). Choosing CTR is a legitimate owner decision, but the
  older document should then be amended so that the repository does not state two policies.
- `ROADMAP.md` Phase 17: "Legal review of encrypted amateur traffic per band … nothing enabled by default". Still
  binding; see [REGULATORY_REVIEW.md](REGULATORY_REVIEW.md).
- Existing TX rule (`firmware/host_interface/m17_tnc.c`, `docs/architecture/TX_AUTHORIZATION.md`): the radio refuses
  any LSF with encryption bits set. Phase 17A does not propose changing it.

## 5. Derived requirements (research findings, not owner decisions)

These follow from R1-R10 and the evidence; each needs owner acceptance before a design phase.

| ID | Derived requirement | Why |
|---|---|---|
| DR1 | A counter block must never repeat under the network key, across every radio, the Home Station and Studio, across reboots, restores and re-flashes | CTR's only security condition besides key secrecy |
| DR2 | Each sender must own a disjoint counter space (sender-unique prefix) | One shared key, many senders |
| DR3 | The counter state must survive power loss, or the nonce must contain enough fresh unpredictable bits | No hardware RNG confirmed on the HR_C7000 (HARDWARE_CAPABILITIES) |
| DR4 | Protected and unprotected content must be distinguishable before decryption, without changing standard M17 framing | R10 and M17 2.2.0 §3.1.2 (packet with encryption type ≠ None shall be discarded) |
| DR5 | The UI must not claim that a message is authentic or that a key is "correct" | R3 gives neither |
| DR6 | Key material must never appear in logs, diagnostics, crash reports, exports, screenshots or Telegram | Existing secrecy rules (PHASE17_SECURITY_DESIGN §5) |
| DR7 | Any on-air use needs a written regulatory confirmation first | ROADMAP Phase 17, REGULATORY_REVIEW |
