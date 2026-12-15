# Phase 17A: open questions and owner decisions

## 1. Owner decisions (needed before Phase 17B design)

| ID | Decision | Options | Phase 17A evidence |
|---|---|---|---|
| D1 | CTR only, or CTR + MAC / AEAD | (a) CTR only, accept malleability; (b) CTR + truncated CMAC (encrypt-then-MAC); (c) AES-GCM / CCM | SECURITY_LIMITATIONS L5 and §4; existing policy in `PHASE17_SECURITY_DESIGN.md` §4 forbids unauthenticated modes; CMAC measured ≈ 276 B on ck803s |
| D2 | Legal path | Which licence category and band; no on-air use before written confirmation | REGULATORY_REVIEW |
| D3 | Accept the key-custody model | Key readable from any radio held in hand; re-key after any loss | HARDWARE_CAPABILITIES §2, KEY_MANAGEMENT_REVIEW §2 |
| D4 | DebugLink in protected profiles | Keep (convenience, recovery) or remove/restrict `READ_MEM` | KEY_MANAGEMENT_REVIEW §2 |
| D5 | Counter persistence | Approve a field in RF's settings record (reservation scheme) or keep the key RAM-only with re-load per boot | KEY_MANAGEMENT_REVIEW §4, IR-17A-03 |
| D6 | Telegram and exports | Never forward protected content / forward with a warning / forward | APPLICATION_BOUNDARIES §3 |
| D7 | Library | BearSSL `aes_ct` (constant-time) or Mbed TLS LTS (process) | LIBRARY_COMPARISON |
| D8 | Who decrypts on the receive side | SDR receiver, Home Station, or both (each copy of the key is a risk) | APPLICATION_BOUNDARIES §3 |
| D9 | Which profiles | lean, lean-net, integration; a separate protected profile off by default (FUTURE_CAPABILITIES §1 required one) | MEMORY_FEASIBILITY |
| D10 | Amend `PHASE17_SECURITY_DESIGN.md` | Record the CTR decision so the repository states one policy | REQUIREMENTS §4 |
| D11 | Cryptoperiod | How often to re-key (time, traffic volume, events) | KEY_MANAGEMENT_REVIEW §3 |

## 2. Open technical questions

| ID | Question | Blocked on |
|---|---|---|
| Q1 | AES cycles/byte and stack high-water on the CK803S | Radio (IR-17A-02) |
| Q2 | Any hardware entropy source and its quality | Radio + datasheet |
| Q3 | Undocumented crypto or key-storage blocks / eFuse function in the HR_C7000 | Datasheet |
| Q4 | Which task calls the cipher, and its measured headroom | Firmware design + radio |
| Q5 | Exact sender-prefix source (flash UID 128-bit, Studio-assigned ID) and size | Design |
| Q6 | Counter block format fixed as 96-bit nonce ‖ 32-bit block counter? | Design (BENCHMARK_RESULTS §3) |
| Q7 | Where the protected indicator lives so that old firmware ignores it cleanly (new VD type vs new VD version) | Design + compatibility tests |
| Q8 | Padding of short messages to hide length? | Owner + design |
| Q9 | A key check value that is safe to display | Independent cryptographic review |
| Q10 | Settings-record write endurance with a reservation scheme | RF settings-store spec + radio |
| Q11 | Mbed TLS 4.x / TF-PSA-Crypto PSA path size on ck803s, if LTS beyond March 2027 is wanted | Measurement |
| Q12 | Does any DebugLink view, crash record or uiSim capture include buffers that would hold plaintext or key | Audit (IR-17A-06) |
| Q13 | How restore/clone of a radio is detected (so protected TX can be blocked) | Design |
| Q14 | Re-verify the Mbed TLS 2026-11 advisory identifier before quoting it outside these notes | Desk check |

## 3. Questions for authorities / professionals

See REGULATORY_REVIEW §5 (Q-REG-1 … Q-REG-7).
