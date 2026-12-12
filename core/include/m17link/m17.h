/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 The DM32-M17-Link Authors
 *
 * M17Link Core: M17 protocol layer (data link + application framing).
 * Written from the M17 Protocol Specification 2.2.0 (M17_spec commit
 * 02ea095dfb87112cf12aa0a24d6f20b8b8430719): prose, tables and formulas only.
 * Verified against the M17 Project conformance vectors (m17-conformance
 * commit f11283bd39659b4ece88326433342f73cad302b8).
 *
 * Conventions
 *  - "bits" arrays are unpacked: one bit per uint8_t, value 0 or 1, MSB first.
 *  - "soft" arrays are uint16_t: 0 = confident 0, 0xFFFF = confident 1,
 *    M17_SOFT_ERASURE (0x7FFF) = no information.
 *  - Byte arrays are big endian, MSB first.
 */
#ifndef M17LINK_M17_H
#define M17LINK_M17_H

#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

#define M17LINK_VERSION_STRING "0.2.0"
#define M17LINK_SPEC_VERSION   "2.2.0"

/* ---- physical constants ---------------------------------------------- */
#define M17_SYMBOL_RATE      4800
#define M17_FRAME_SYMBOLS    192
#define M17_FRAME_BITS       384
#define M17_PAYLOAD_BITS     368
#define M17_SYNC_SYMBOLS     8

#define M17_SYNC_LSF    0x55F7u
#define M17_SYNC_BERT   0xDF55u
#define M17_SYNC_STREAM 0xFF5Du
#define M17_SYNC_PACKET 0x75FFu
#define M17_EOT_WORD    0x555Du

#define M17_SOFT_ERASURE 0x7FFFu

/* ---- sizes ------------------------------------------------------------ */
#define M17_LSF_BYTES        30
#define M17_LSD_BYTES        28
#define M17_LICH_BYTES       6
#define M17_STREAM_PAYLOAD   16
#define M17_PACKET_CHUNK     25
#define M17_PACKET_MAX_FRAMES 33
#define M17_PACKET_MAX_DATA  823   /* application data incl. type specifier */
#define M17_BERT_BITS        197

/* ---- CRC (spec 2.6) --------------------------------------------------- */
uint16_t m17_crc16(const uint8_t *data, size_t len);

/* ---- addresses (spec appendix A) --------------------------------------- */
typedef enum {
    M17_ADDR_RESERVED = 0,
    M17_ADDR_STANDARD,
    M17_ADDR_HASH,       /* extended, "#..." */
    M17_ADDR_EXTENDED,   /* extended, application defined */
    M17_ADDR_BROADCAST,
} m17_addr_category_t;

#define M17_ADDR_BROADCAST_VALUE 0xFFFFFFFFFFFFULL
#define M17_ADDR_STANDARD_MAX    0xEE6B27FFFFFFULL   /* 40^9 - 1 */
#define M17_ADDR_HASH_MIN        0xEE6B28000001ULL
#define M17_ADDR_HASH_MAX        0xF46108FFFFFFULL

/* Encode text ("AB1CD", "@ALL", "#M17") to a 48-bit address.
 * Returns 0 on success, -1 if the text must be rejected. */
int m17_addr_encode(const char *text, uint64_t *addr);
/* Decode; out must hold at least 11 bytes. Returns category. Reserved and
 * application-extended addresses yield an empty string. */
m17_addr_category_t m17_addr_decode(uint64_t addr, char *out, size_t outlen);
void     m17_addr_to_bytes(uint64_t addr, uint8_t out[6]);
uint64_t m17_addr_from_bytes(const uint8_t in[6]);
const char *m17_addr_category_name(m17_addr_category_t c);

/* ---- TYPE field (spec 3.1.2) ------------------------------------------ */
#define M17_TYPE_STREAM        0x0001u
#define M17_TYPE_DT_SHIFT      1
#define M17_TYPE_DT_RESERVED   0u
#define M17_TYPE_DT_DATA       1u
#define M17_TYPE_DT_VOICE      2u
#define M17_TYPE_DT_VOICE_DATA 3u
#define M17_TYPE_ET_SHIFT      3
#define M17_TYPE_ET_NONE       0u
#define M17_TYPE_ET_SCRAMBLER  1u
#define M17_TYPE_ET_AES        2u
#define M17_TYPE_ES_SHIFT      5
#define M17_TYPE_META_TEXT     0u
#define M17_TYPE_META_GNSS     1u
#define M17_TYPE_META_EXTCALL  2u
#define M17_TYPE_CAN_SHIFT     7
#define M17_TYPE_SIGNED        0x0800u

typedef struct {
    bool     stream;          /* false = packet mode */
    uint8_t  data_type;       /* 0..3 */
    uint8_t  enc_type;        /* 0..3 */
    uint8_t  enc_subtype;     /* 0..3: key length or META type */
    bool     signed_stream;
    uint8_t  can;             /* 0..15 */
    uint8_t  reserved_bits;   /* bits 12-15, should be 0 */
} m17_type_t;

uint16_t m17_type_pack(const m17_type_t *t);
void     m17_type_unpack(uint16_t v, m17_type_t *t);

/* ---- Link Setup Frame contents ---------------------------------------- */
typedef struct {
    uint64_t dst;
    uint64_t src;
    uint16_t type;
    uint8_t  meta[14];
} m17_lsf_t;

void m17_lsf_to_bytes(const m17_lsf_t *l, uint8_t out[M17_LSF_BYTES]); /* adds CRC */
/* returns true if CRC is valid */
bool m17_lsf_from_bytes(const uint8_t in[M17_LSF_BYTES], m17_lsf_t *l);

/* ---- bit helpers ------------------------------------------------------- */
void m17_bytes_to_bits(const uint8_t *bytes, size_t nbits, uint8_t *bits);
void m17_bits_to_bytes(const uint8_t *bits, size_t nbits, uint8_t *bytes); /* zero-pads */

/* ---- FEC building blocks ---------------------------------------------- */
uint32_t m17_golay24_encode(uint16_t data12);
/* returns data, sets *errors (0..3) or -1 if uncorrectable */
uint16_t m17_golay24_decode(uint32_t codeword, int *errors);
/* Soft Golay: 24 soft values, MSB first. Returns data, *errors = estimated
 * flipped hard bits, -1 if no codeword within distance 3 (best guess kept). */
uint16_t m17_golay24_decode_soft(const uint16_t soft[24], int *errors);

/* Convolutional encoder K=5, rate 1/2 (appendix C). Appends the 4 flush
 * bits. in: n bits; out: 2*(n+4) bits. */
void m17_conv_encode(const uint8_t *in, size_t n, uint8_t *out);

typedef enum { M17_PUNCT_P1 = 1, M17_PUNCT_P2 = 2, M17_PUNCT_P3 = 3 } m17_punct_t;
/* Puncture n type-2 bits. Returns number of output bits. */
size_t m17_puncture(const uint8_t *in, size_t n, m17_punct_t p, uint8_t *out);
/* Depuncture soft bits into n_type2 slots (erasures where removed). */
size_t m17_depuncture_soft(const uint16_t *in, size_t n_in, m17_punct_t p,
                           uint16_t *out, size_t n_type2);

/* Soft Viterbi decoder. soft: 2*(n+4) type-2 soft bits. out: n bits.
 * Returns the path metric (lower = better); 0 means every hard bit agreed. */
uint32_t m17_viterbi_decode_soft(const uint16_t *soft, size_t n, uint8_t *out);

void m17_interleave(const uint8_t in[M17_PAYLOAD_BITS], uint8_t out[M17_PAYLOAD_BITS]);
void m17_deinterleave(const uint8_t in[M17_PAYLOAD_BITS], uint8_t out[M17_PAYLOAD_BITS]);
void m17_deinterleave_soft(const uint16_t in[M17_PAYLOAD_BITS], uint16_t out[M17_PAYLOAD_BITS]);
void m17_randomize(uint8_t bits[M17_PAYLOAD_BITS]);           /* in place, self-inverse */
void m17_derandomize_soft(uint16_t soft[M17_PAYLOAD_BITS]);   /* in place */

/* ---- symbols ----------------------------------------------------------- */
int8_t m17_dibit_to_symbol(uint8_t dibit);
uint8_t m17_symbol_to_dibit(int8_t sym);
void m17_bits_to_symbols(const uint8_t *bits, size_t nbits, int8_t *syms);
void m17_symbols_to_bits(const int8_t *syms, size_t nsym, uint8_t *bits);
void m17_sync_symbols(uint16_t word, int8_t out[8]);

/* ---- frames: encode ---------------------------------------------------- */
/* Each produces 384 frame bits (sync + payload) unpacked. Optional stage
 * buffers (may be NULL) record intermediate bit types for diagnostics. */
typedef struct {
    uint8_t type1[256]; size_t n_type1;
    uint8_t type2[512]; size_t n_type2;
    uint8_t type3[M17_PAYLOAD_BITS];
    uint8_t type4[M17_PAYLOAD_BITS];
    uint8_t randomized[M17_PAYLOAD_BITS];
    uint8_t lich_encoded[96];
} m17_stages_t;

void m17_encode_lsf(const uint8_t lsf[M17_LSF_BYTES], uint8_t frame[M17_FRAME_BITS], m17_stages_t *st);
void m17_encode_stream(const uint8_t lich[M17_LICH_BYTES], uint16_t fn,
                       const uint8_t payload[M17_STREAM_PAYLOAD],
                       uint8_t frame[M17_FRAME_BITS], m17_stages_t *st);
void m17_lich_from_lsf(const uint8_t lsf[M17_LSF_BYTES], uint8_t cnt, uint8_t lich[M17_LICH_BYTES]);
void m17_encode_packet_frame(const uint8_t chunk[M17_PACKET_CHUNK], bool eof, uint8_t counter,
                             uint8_t frame[M17_FRAME_BITS], m17_stages_t *st);
void m17_encode_bert_frame(const uint8_t type1[M17_BERT_BITS], uint8_t frame[M17_FRAME_BITS], m17_stages_t *st);
void m17_preamble_symbols(bool bert, int8_t out[M17_FRAME_SYMBOLS]);
void m17_eot_symbols(int8_t out[M17_FRAME_SYMBOLS]);

/* ---- frames: decode (from 368 soft payload bits after the sync) ------- */
typedef struct {
    uint32_t viterbi_metric;   /* accumulated soft metric of the chosen path */
    int      corrected_bits;   /* type-3 hard bits that differ from re-encode */
} m17_fec_stats_t;

bool m17_decode_lsf(const uint16_t soft[M17_PAYLOAD_BITS], uint8_t lsf[M17_LSF_BYTES], m17_fec_stats_t *fs);

typedef struct {
    uint8_t  lich[M17_LICH_BYTES];
    bool     lich_ok;           /* all four Golay words correctable */
    int      lich_errors;       /* total corrected Golay bits, or -1 */
    uint8_t  lich_cnt;
    uint16_t fn;                /* raw 16 bits including EoS flag */
    uint8_t  payload[M17_STREAM_PAYLOAD];
    m17_fec_stats_t fec;
} m17_stream_frame_t;
void m17_decode_stream(const uint16_t soft[M17_PAYLOAD_BITS], m17_stream_frame_t *f);

typedef struct {
    uint8_t chunk[M17_PACKET_CHUNK];
    bool    eof;
    uint8_t counter;
    m17_fec_stats_t fec;
} m17_packet_frame_t;
void m17_decode_packet_frame(const uint16_t soft[M17_PAYLOAD_BITS], m17_packet_frame_t *f);
void m17_decode_bert_frame(const uint16_t soft[M17_PAYLOAD_BITS], uint8_t type1[M17_BERT_BITS], m17_fec_stats_t *fs);

/* Hard frame helper: 384 frame bits -> soft payload (derandomized,
 * deinterleaved), returns the sync word found in the first 16 bits. */
uint16_t m17_frame_bits_to_soft(const uint8_t frame[M17_FRAME_BITS], uint16_t soft[M17_PAYLOAD_BITS]);
/* Same, for 184 soft payload symbols already split into soft bits (368),
 * still randomized and interleaved (as on air). */
void m17_payload_soft_prepare(const uint16_t onair[M17_PAYLOAD_BITS], uint16_t soft[M17_PAYLOAD_BITS]);

/* ---- packet data (spec 2.9, 3.3) --------------------------------------- */
int  m17_dts_encode(uint32_t value, uint8_t out[4]);           /* returns length or -1 */
int  m17_dts_decode(const uint8_t *in, size_t len, uint32_t *value); /* returns length or -1 */

/* Build the Single Packet (data + CRC) and split into frames. data includes
 * the type specifier. Returns frame count (1..33) or -1. */
int m17_packet_split(const uint8_t *data, size_t len,
                     uint8_t chunks[M17_PACKET_MAX_FRAMES][M17_PACKET_CHUNK],
                     bool eof[M17_PACKET_MAX_FRAMES], uint8_t counter[M17_PACKET_MAX_FRAMES]);

typedef struct {
    uint8_t  buf[M17_PACKET_MAX_FRAMES * M17_PACKET_CHUNK];
    size_t   len;           /* bytes collected so far (incl. CRC once done) */
    int      next;          /* next expected frame counter */
    bool     complete;
    bool     crc_ok;
    bool     error;         /* sequence error / overflow */
} m17_packet_rx_t;
void m17_packet_rx_reset(m17_packet_rx_t *p);
/* returns true when the packet is complete (check crc_ok) */
bool m17_packet_rx_push(m17_packet_rx_t *p, const m17_packet_frame_t *f);
/* data length excluding CRC (valid when complete) */
size_t m17_packet_rx_data_len(const m17_packet_rx_t *p);

/* ---- BERT (spec 2.10, appendix G) ------------------------------------- */
typedef struct { uint16_t state; } m17_prbs9_t;
void    m17_prbs9_init(m17_prbs9_t *p);
uint8_t m17_prbs9_next(m17_prbs9_t *p);

typedef struct {
    uint16_t lfsr;
    int      good_run;
    bool     synced;
    uint8_t  window[128];
    int      win_pos, win_fill, win_errors;
    uint64_t bits_counted;
    uint64_t errors_counted;
    uint32_t resyncs;
} m17_bert_rx_t;
void m17_bert_rx_init(m17_bert_rx_t *b);
void m17_bert_rx_push(m17_bert_rx_t *b, uint8_t bit);

/* ---- META helpers (spec 3.1.3) ----------------------------------------- */
typedef struct {
    uint8_t source, station_type, validity, radius_log2;
    uint16_t bearing;
    double  lat_deg, lon_deg, alt_m, speed_kmh;
} m17_gnss_t;
void m17_meta_gnss_decode(const uint8_t meta[14], m17_gnss_t *g);
void m17_meta_gnss_encode(const m17_gnss_t *g, uint8_t meta[14]);

/* Accumulates up to 4 Text Data blocks. */
typedef struct { uint8_t have, need; char text[53]; } m17_meta_text_t;
void m17_meta_text_reset(m17_meta_text_t *t);
/* returns true when complete */
bool m17_meta_text_push(m17_meta_text_t *t, const uint8_t meta[14]);

#ifdef __cplusplus
}
#endif
#endif
