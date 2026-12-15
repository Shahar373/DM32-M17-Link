# Phase 17A: memory feasibility of AES-256-CTR on the DM-32UV

**Labels.** **MEASURED-BUILD**: cross-compiled for ck803s in this session and sized (never run). **MEASURED-REPO**:
measured earlier and recorded in this repository. **ESTIMATED**: reasoned from code size of similar parts; ranges,
not promises. **UNKNOWN**: needs the radio. Nothing in this page changes a firmware budget.

## 1. Baseline (verified against the reports)

Source: `docs/phase16/MEMORY_REPORT.md:24-27` (static accounting, "accounting OK"), `docs/phase16/STACK_REPORT.md` §1.
Region sizes: flash 901,120 B, RAM 211,456 B. These are Phase 16 numbers; Phase 16.1 may change them.

| Profile | Flash used | Flash free | RAM used | RAM free | Free after the 32 KiB / 8 KiB reserve |
|---|---:|---:|---:|---:|---|
| m17link-lean | 642,520 | 258,600 | 164,632 | 46,824 | 225,832 flash / 38,632 RAM |
| m17link-lean-net | 670,080 | 231,040 | 172,688 | 38,768 | 198,272 / 30,576 |
| m17link-integration | 758,716 | 142,404 | 184,520 | 26,936 | 109,636 / 18,744 |

The brief's figures match the reports exactly. Two facts limit what "free RAM" means:

- **Task stacks live in the FreeRTOS heap** (33,152 B, counted as used). One physical heap reading: 6,776 B free.
  A larger or new task stack is paid from that heap, not from "RAM free".
- **Free stack per task (static):** UI 416 B (gate 384), radio 680-736 B, host 904-1,228 B, audio 1,620 B
  (`STACK_REPORT.md` §1). These are static worst cases; no hardware high-water marks exist yet.

## 2. Library cost on ck803s (MEASURED-BUILD)

`ld -r --gc-sections` partial link of only what init/ctr/wipe reach, `-Os`; libc `memcpy/memset/memmove` left
undefined (every image links them). Details and method: [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md).

| Variant | Code (.text) | Constants (.rodata) | Flash total | Static RAM (.bss, includes context) | Context | Largest frame | Deepest chain (static, by hand) |
|---|---:|---:|---:|---:|---:|---:|---:|
| BearSSL `aes_ct` (constant-time) | 2,244 | 34 | **2,278** | 248 | 248 | 584 | **≈ 720** (ctr_run 584 + bitslice_encrypt 44 + Sbox 92) |
| Mbed TLS 3.6.8 ROM + FEWER tables, encrypt only | 2,224 | 1,328 | **3,552** | 280 | 280 | 96 | **≈ 212** (adapter 68 + crypt_ctr 48 + internal_encrypt 96) |
| Mbed TLS 3.6.8 ROM tables | 2,140 | 4,400 | 6,540 | 280 | 280 | 108 | ≈ 224 |
| Mbed TLS 3.6.8 default (tables built in RAM) | 2,728 | 8 | 2,736 | **9,028** | 280 | 576 | key setup ≈ 650 |
| BearSSL `aes_small` | 1,070 | 320 | 1,390 | 248 | 248 | 120 | ≈ 250 |
| BearSSL `aes_big` | 1,242 | 1,344 | 2,586 | 248 | 248 | 80 | ≈ 210 |
| wolfCrypt 5.9.4 small tables | 2,580 | 316 | 2,896 | 300 | 292 | 84 | ≈ 236 |
| wolfCrypt 5.9.4 default | 4,936 | 4,156 | 9,092 | 300 | 292 | 68 | ≈ 220 |
| wolfCrypt 5.9.4 bitsliced | 12,350 | 30 | 12,380 | **123,176** | 123,172 | 2,060 | – (does not fit) |
| tiny-AES-c | 722 | 271 | 993 | 256 | 256 | 56 | ≈ 112 |
| RadioFoundry's own AES-256 core (in integration only) | – | – | 760 (+64 CTR est.) | 240 | 240 | 80 | MEASURED-REPO (`FUTURE_FEATURE_BUDGET.md` H1) |

Observations:
- Every viable candidate costs **under 4 KB of flash and under 300 B of static RAM**.
- Mbed TLS's default configuration generates 8 KB of tables **in RAM**; `MBEDTLS_AES_ROM_TABLES` is mandatory here.
- wolfCrypt's bitsliced (constant-time) option needs 123 KB of RAM for its context: impossible on this radio.
- The constant-time BearSSL option is the stack-heaviest (≈ 0.7 KB): it cannot run in the UI task (416 B free).

## 3. Whole-feature estimate

| Part | Flash | Static RAM | Stack / temporary | Label |
|---|---:|---:|---|---|
| AES-256 + CTR library (BearSSL `aes_ct`; Mbed TLS in brackets) | 2,278 (3,552) | 248 (280) context | ≈ 720 (≈ 212) deepest | MEASURED-BUILD |
| Key in RAM (32 B) and its loaded/absent state | – | 40 | – | ESTIMATED |
| Counter state (sender prefix + counter + reservation end) | – | 16 | – | ESTIMATED |
| Counter reservation field in the settings record | +8 B of the settings record in data flash | – | – | ESTIMATED (pattern of `settings_t.aes_mi_res`) |
| Envelope build/parse, protected/unprotected switch, refusal paths | 1,500-3,000 | 32 | ≤ 128 | ESTIMATED (`m17l_vd.c` per-field code is 100-200 B) |
| UI: status line, settings rows, message badges, EN + HE strings | 1,500-3,000 | 64 | ≤ 96 | ESTIMATED (Hebrew cost ≈ 11 KB for the whole UI) |
| Key provisioning receiver (one write-only command; see KEY_MANAGEMENT_REVIEW) | 500-1,500 | 0-48 | ≤ 96 | ESTIMATED |
| Temporary message buffers | 0 if in place; ≤ 112 B (VD) or ≤ 823 B (packet) if copied | – | – | ESTIMATED; design should encrypt in place |
| Task stack headroom for the crypto call | – | 0-1,024 **from the heap** | – | ESTIMATED; depends on which task calls it |
| **Total** | **≈ 5.8-9.8 KB** (Mbed TLS: ≈ 7-11 KB) | **≈ 0.4-0.5 KB** + up to 1 KB heap | ≈ 0.25-0.75 KB on the calling task | MIXED |

### Against the budget

| Profile | Flash after reserve | Feature (upper) | Share | RAM after reserve | Feature (upper, incl. 1 KB stack) | Share |
|---|---:|---:|---:|---:|---:|---:|
| lean | 225,832 | 11,000 | 4.9 % | 38,632 | 1,550 | 4.0 % |
| lean-net | 198,272 | 11,000 | 5.5 % | 30,576 | 1,550 | 5.1 % |
| integration | 109,636 | 11,000 | 10.0 % | 18,744 | 1,550 | 8.3 % |

Static flash and RAM are **not** a constraint in any profile. The binding resources are elsewhere:

1. **Stack and heap.** The heap's only reading is 6,776 B free; the UI task sits 32 B above its gate. The crypto
   call must run in a task with measured headroom (host or radio task: 680-1,228 B free, static), or a stack must
   grow by about 1 KB from the heap. Either needs a hardware high-water reading first (IR-17A-02).
2. **Persistent storage for the counter.** Not a size problem (8 B), but a design and validation problem: the
   messenger has no persistence on the radio today; RF's settings store does (IR-17A-03).
3. **CPU time.** Unknown on the CK803S. A rough bound: even at 1,000 cycles/byte (far slower than typical software
   AES on 32-bit cores), a 112-byte message costs ≈ 0.7 ms at 168 MHz against an air time of tens to hundreds of ms.
   That is reasoning, not a measurement (ESTIMATED; U3 in HARDWARE_CAPABILITIES).

## 4. Initialization and key representation

- Key schedule: AES-256 expands 32 B into 15 round keys (240 B). BearSSL `aes_ct` stores 248 B, Mbed TLS 280 B.
  It can be computed once when the key is loaded (context in static RAM) or per message on the stack (saves ≈ 250 B
  of static RAM, costs ≈ 0.5 KB more stack and one key schedule per message). Host timing of one key setup: about
  0.1-1.2 µs on x86 (not transferable).
- Library configuration overhead is zero at run time for the measured builds (compile-time macros only).
- Wiping: the context and any stack copy must be zeroized after use or key change (`mbedtls_platform_zeroize`;
  BearSSL has no wipe helper, the adapter's volatile loop shows the pattern).

## 5. Conclusion

Memory is **sufficient** for AES-256-CTR in every profile, with the 32 KiB / 8 KiB reserve untouched, provided the
design (a) uses ROM tables or a constant-time bitsliced core, (b) encrypts in place, and (c) runs the cipher in a task
whose stack headroom has been measured on the radio. Measured: library sizes, context sizes, static frames.
Estimated: everything else. Not known: CPU time, real stack high-water, heap headroom under load.
