# Phase 17A: AES-256-CTR, what it provides and what it does not

Primary references: NIST FIPS 197 (2001; FIPS 197-upd1, 9 May 2023, editorial update only), NIST SP 800-38A (2001)
§6.5 and Appendix B (counter blocks), NIST SP 800-38A Rev. 1 initial public draft (9 Dec 2026, comments to 29 Jan
2027; not yet fetched in full: details UNSURE), NIST SP 800-57 Part 1 (key management). Links: [REFERENCES.md](REFERENCES.md).

## Part 1: technical explanation (developers)

### 1.1 AES

AES (FIPS 197) is a block cipher: a keyed permutation E_K on 128-bit blocks. Key lengths 128, 192, 256 bits;
AES-256 uses 14 rounds and a key schedule of 15 × 128-bit round keys (240 B). AES alone encrypts exactly one
16-byte block; a **mode of operation** turns it into a cipher for messages.

### 1.2 A 256-bit key

A uniformly random 256-bit key has 2^256 possible values. Exhaustive search is not a realistic threat, and the
256-bit length also keeps a large margin against generic quantum search (Grover reduces the work to about 2^128).
The length says nothing about how the key is **generated, stored, copied or leaked**, which is where real systems
fail. A key derived from a password, a callsign or a date is not a 256-bit key in any useful sense.

### 1.3 CTR mode (SP 800-38A §6.5)

```
T_j  = counter block j (128 bits), all distinct under one key
O_j  = E_K(T_j)                     keystream block
C_j  = P_j XOR O_j                  (last block: only the bytes needed)
```

Decryption is the same operation. Properties:
- **Length-preserving:** ciphertext length = plaintext length, no padding. The length of the content is visible.
- **Encryption-only use of AES:** decryption also uses E_K, so AES decryption code is not needed
  (`MBEDTLS_BLOCK_CIPHER_NO_DECRYPT`).
- **Random access and parallel:** block j needs only T_j. Errors do not propagate: one flipped ciphertext bit flips
  exactly one plaintext bit.
- **Small state:** key schedule plus a 16-byte counter block.
- **Counter format is a design choice.** SP 800-38A Appendix B suggests a nonce part and a block-counter part.
  Libraries differ: Mbed TLS, wolfCrypt, tiny-AES and pyca/cryptography increment the whole 128-bit block; BearSSL's
  CTR API increments only a 32-bit counter after a 96-bit IV. In this session's cross-check the two conventions give
  different keystreams when the low 32 bits wrap (BENCHMARK_RESULTS §3). A design must fix one convention and keep
  each message far from the wrap.

### 1.4 The uniqueness requirement

CTR is secure (IND-CPA, in the standard proofs) only while **no counter block is ever used twice under the same
key**. If T is reused for two plaintexts P and P′, then C ⊕ C′ = P ⊕ P′: the keystream cancels. With structured
content (UTF-8 text, a fixed location layout, VD headers) P ⊕ P′ is usually enough to recover both. One reuse is
a confidentiality failure for the messages involved, not a gradual weakening.

With one shared key and many radios, uniqueness is a **system** property: every sender, across reboots, factory
resets, firmware re-installs, configuration restores and cloned backups, must use a counter space no other sender
uses. CTR does not need unpredictable counters, only unique ones.

### 1.5 What CTR does not provide

| Not provided | Consequence |
|---|---|
| Integrity | An attacker who flips ciphertext bits flips the same plaintext bits, without the key. With a known layout (location `lat_e7` at a fixed offset) the change is targeted |
| Authentication | Any key holder, or anyone replaying a recording, produces ciphertext that decrypts normally |
| Wrong-key detection | Decrypting with the wrong key returns uniform-looking bytes; nothing in CTR says "wrong key" |
| Replay protection | A recorded transmission decrypts again later |
| Metadata protection | Who, to whom, when, how long |
| Forward secrecy | When the key leaks, every recording made under it becomes readable |

### 1.6 Confidentiality versus authentication

Confidentiality: only key holders can read. Authentication (integrity of data origin): the receiver can tell that
the bytes came unmodified from a key holder. They are independent. NIST's approved way to get both from AES is an
AEAD mode (GCM, SP 800-38D; CCM, SP 800-38C) or CTR plus a MAC in encrypt-then-MAC order (e.g. CMAC, SP 800-38B).
The M17 specification itself warns that its AES-CTR "is malleable … recipients of AES-encrypted data must not trust
that the data is authentic" (M17 2.2.0 §3.2.2).

### 1.7 CRC versus cryptographic integrity

The M17 packet CRC (CRC-16, polynomial 0x5935) and the VD CRC detect **random** transmission errors. A CRC is a
linear function with no key: anyone can compute it, and under CTR an attacker can even fix it up without
decrypting, because CRC(P ⊕ Δ) = CRC(P) ⊕ CRC(Δ) ⊕ CRC(0) for equal lengths. So:
- A CRC over plaintext, encrypted with the plaintext, catches accidental corruption and catches a wrong key with
  probability about 1 − 2^-16. That is a useful **diagnostic**, never a security check.
- A MAC (keyed) is the only thing that detects deliberate modification.

### 1.8 Processing characteristics and constrained devices

AES-CTR needs only AES encryption, a counter and XOR. Code is 1-4 KB, state ≈ 250-300 B (BENCHMARK_RESULTS).
Software AES is either table-based (fast, data-dependent memory access → possible cache-timing leakage) or bitsliced
(constant-time, slower, more stack). The CK803S has no AES instructions and no documented AES engine. For short
messages (≤ 112 B VD, ≤ 823 B packet) cost is dominated by key setup if the key is expanded per message.

### 1.9 Incorrect counter management (failure modes)

| Mistake | Result |
|---|---|
| Counter in RAM only, restarts at 0 after power-on | Every boot reuses the first counters: two-time pad |
| Counter persisted, then a backup restored or a radio cloned | Counters rewind to an old value: reuse |
| Same sender prefix on two radios (copied settings, same callsign) | Both use the same counter space |
| Counter derived from time without a guaranteed-monotonic clock | Reuse after the clock is reset or jumps back |
| Random 96-bit nonces without a validated entropy source | Collisions far earlier than the birthday bound, or identical nonces after each boot |
| Counter crossing the library's increment width (32-bit vs 128-bit) | Keystream overlap with another message, or interoperability failure |

### 1.10 Key compromise

AES-256-CTR has no forward secrecy. Anyone who obtains the key reads every past recording and every future message
until the key is replaced on every device, and can produce messages others will accept as network traffic.

## Part 2: הסבר פשוט לבעל הפרויקט (עברית)

**מה זה AES?** "מנעול" מתמטי תקני (של NIST, ארה"ב) שמערבב 16 בתים של מידע בעזרת מפתח. בלי המפתח, הבתים נראים
כמו רעש אקראי.

**מה זה מפתח של 256 ביט?** מספר סודי ארוך מאוד. לנחש אותו בכוח אינו מעשי, גם לא במחשבים עתידיים. החולשה האמיתית
אינה האורך, אלא **איפה המפתח שמור ומי יכול להעתיק אותו**.

**מה זה CTR?** שיטה שבה AES מייצר "רצועת רעש" סודית, ומחברים אותה (XOR) להודעה. המקלט, שיש לו אותו מפתח, מייצר
את אותה רצועה ומחזיר את ההודעה. ההודעה המוצפנת באורך זהה בדיוק להודעה המקורית.

**הכלל החשוב ביותר:** אסור **אף פעם** להשתמש באותה "רצועת רעש" פעמיים. כל הודעה, מכל מכשיר ברשת, חייבת מונה
(counter) ייחודי. אם שתי הודעות יוצאות עם אותו מונה ואותו מפתח, מי שמקליט את שתיהן יכול לרוב לקרוא את שתיהן,
בלי המפתח. זה יכול לקרות בקלות אחרי כיבוי והדלקה, שחזור גיבוי, או העתקת הגדרות ממכשיר למכשיר. זו הסכנה מספר 1
בתכנון.

**מה CTR נותן?** סודיות: מי שאין לו את המפתח לא יקרא את תוכן ההודעה או את המיקום.

**מה CTR לא נותן?**
- לא מגלה אם מישהו **שינה** את ההודעה בדרך. אפשר "להפוך ביטים" בהודעה המוצפנת ולשנות את התוכן, למשל להזיז מיקום,
  בלי לדעת את המפתח.
- לא מוכיח **מי שלח**. כל מי שיש לו את המפתח המשותף יכול לשלוח "בשם" כל אחד.
- לא מזהה **מפתח שגוי**. מפתח לא נכון פשוט נותן ג'יבריש.
- לא מונע **שידור חוזר** של הקלטה ישנה.
- לא מסתיר **מי מדבר עם מי, מתי וכמה**. אות הקריאה, השעה ואורך ההודעה גלויים.

**CRC אינו הגנה.** בדיקת ה-CRC שקיימת היום מגלה שגיאות קליטה אקראיות. היא לא מגלה שינוי מכוון, כי כל אחד יכול
לחשב CRC.

**אם המפתח דולף:** כל ההודעות שהוקלטו אי פעם עם המפתח הזה נחשפות, ולא רק ההודעות מהיום והלאה.
