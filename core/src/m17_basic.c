/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 The DM32-M17-Link Authors
 * CRC, addresses, TYPE, LSF packing, bit and symbol helpers (M17 2.2.0). */
#include "m17link/m17.h"
#include <string.h>
#include <ctype.h>

/* ---- CRC-16, poly 0x5935, init 0xFFFF, no reflection, no final XOR ---- */
uint16_t m17_crc16(const uint8_t *data, size_t len)
{
    uint16_t crc = 0xFFFF;
    for (size_t i = 0; i < len; i++) {
        crc ^= (uint16_t)data[i] << 8;
        for (int b = 0; b < 8; b++)
            crc = (crc & 0x8000) ? (uint16_t)((crc << 1) ^ 0x5935) : (uint16_t)(crc << 1);
    }
    return crc;
}

/* ---- addresses -------------------------------------------------------- */
static const char M17_ALPHABET[] = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/.";

static int char_value(char c)
{
    c = (char)toupper((unsigned char)c);
    const char *p = strchr(M17_ALPHABET, c);
    if (!p || c == '\0') return -1;
    return (int)(p - M17_ALPHABET);
}

static int encode_standard(const char *s, size_t maxlen, uint64_t *addr)
{
    size_t n = strlen(s);
    if (n == 0 || n > maxlen) return -1;
    uint64_t v = 0;
    for (size_t i = n; i-- > 0;) {
        int cv = char_value(s[i]);
        if (cv < 0) return -1;
        v = v * 40u + (uint64_t)cv;
    }
    if (v == 0) return -1; /* only spaces */
    *addr = v;
    return 0;
}

int m17_addr_encode(const char *text, uint64_t *addr)
{
    if (!text || !addr) return -1;
    if (text[0] == '@' && toupper((unsigned char)text[1]) == 'A' && toupper((unsigned char)text[2]) == 'L' &&
        toupper((unsigned char)text[3]) == 'L' && text[4] == '\0') { *addr = M17_ADDR_BROADCAST_VALUE; return 0; }
    if (text[0] == '#') {
        uint64_t v;
        if (encode_standard(text + 1, 8, &v) != 0) return -1;
        *addr = v + 0xEE6B28000000ULL; /* + 40^9 */
        return 0;
    }
    return encode_standard(text, 9, addr);
}

static void decode_standard(uint64_t v, char *out, size_t outlen)
{
    size_t i = 0;
    while (v && i + 1 < outlen) { out[i++] = M17_ALPHABET[v % 40u]; v /= 40u; }
    out[i] = '\0';
}

m17_addr_category_t m17_addr_decode(uint64_t addr, char *out, size_t outlen)
{
    if (outlen) out[0] = '\0';
    addr &= 0xFFFFFFFFFFFFULL;
    if (addr == 0 || addr == 0xEE6B28000000ULL) return M17_ADDR_RESERVED;
    if (addr == M17_ADDR_BROADCAST_VALUE) {
        if (outlen >= 5) strcpy(out, "@ALL");
        return M17_ADDR_BROADCAST;
    }
    if (addr <= M17_ADDR_STANDARD_MAX) { decode_standard(addr, out, outlen); return M17_ADDR_STANDARD; }
    if (addr <= M17_ADDR_HASH_MAX) {
        if (outlen >= 2) { out[0] = '#'; decode_standard(addr - 0xEE6B28000000ULL, out + 1, outlen - 1); }
        return M17_ADDR_HASH;
    }
    return M17_ADDR_EXTENDED;
}

const char *m17_addr_category_name(m17_addr_category_t c)
{
    switch (c) {
    case M17_ADDR_STANDARD: return "standard";
    case M17_ADDR_HASH: return "extended"; /* hash addresses are in the extended category (spec A.3) */
    case M17_ADDR_EXTENDED: return "extended";
    case M17_ADDR_BROADCAST: return "broadcast";
    default: return "reserved";
    }
}

void m17_addr_to_bytes(uint64_t addr, uint8_t out[6])
{
    for (int i = 0; i < 6; i++) out[i] = (uint8_t)(addr >> (8 * (5 - i)));
}

uint64_t m17_addr_from_bytes(const uint8_t in[6])
{
    uint64_t v = 0;
    for (int i = 0; i < 6; i++) v = (v << 8) | in[i];
    return v;
}

/* ---- TYPE ------------------------------------------------------------ */
uint16_t m17_type_pack(const m17_type_t *t)
{
    uint16_t v = 0;
    v |= t->stream ? 1u : 0u;
    v |= (uint16_t)((t->data_type & 3u) << M17_TYPE_DT_SHIFT);
    v |= (uint16_t)((t->enc_type & 3u) << M17_TYPE_ET_SHIFT);
    v |= (uint16_t)((t->enc_subtype & 3u) << M17_TYPE_ES_SHIFT);
    v |= (uint16_t)((t->can & 15u) << M17_TYPE_CAN_SHIFT);
    if (t->signed_stream) v |= M17_TYPE_SIGNED;
    v |= (uint16_t)((t->reserved_bits & 15u) << 12);
    return v;
}

void m17_type_unpack(uint16_t v, m17_type_t *t)
{
    t->stream = v & 1u;
    t->data_type = (v >> M17_TYPE_DT_SHIFT) & 3u;
    t->enc_type = (v >> M17_TYPE_ET_SHIFT) & 3u;
    t->enc_subtype = (v >> M17_TYPE_ES_SHIFT) & 3u;
    t->can = (v >> M17_TYPE_CAN_SHIFT) & 15u;
    t->signed_stream = (v & M17_TYPE_SIGNED) != 0;
    t->reserved_bits = (v >> 12) & 15u;
}

/* ---- LSF bytes --------------------------------------------------------- */
void m17_lsf_to_bytes(const m17_lsf_t *l, uint8_t out[M17_LSF_BYTES])
{
    m17_addr_to_bytes(l->dst, out);
    m17_addr_to_bytes(l->src, out + 6);
    out[12] = (uint8_t)(l->type >> 8);
    out[13] = (uint8_t)l->type;
    memcpy(out + 14, l->meta, 14);
    uint16_t crc = m17_crc16(out, M17_LSD_BYTES);
    out[28] = (uint8_t)(crc >> 8);
    out[29] = (uint8_t)crc;
}

bool m17_lsf_from_bytes(const uint8_t in[M17_LSF_BYTES], m17_lsf_t *l)
{
    l->dst = m17_addr_from_bytes(in);
    l->src = m17_addr_from_bytes(in + 6);
    l->type = (uint16_t)((in[12] << 8) | in[13]);
    memcpy(l->meta, in + 14, 14);
    return m17_crc16(in, M17_LSF_BYTES) == 0;
}

/* ---- bits ------------------------------------------------------------- */
void m17_bytes_to_bits(const uint8_t *bytes, size_t nbits, uint8_t *bits)
{
    for (size_t i = 0; i < nbits; i++) bits[i] = (bytes[i >> 3] >> (7 - (i & 7))) & 1u;
}

void m17_bits_to_bytes(const uint8_t *bits, size_t nbits, uint8_t *bytes)
{
    memset(bytes, 0, (nbits + 7) / 8);
    for (size_t i = 0; i < nbits; i++)
        if (bits[i]) bytes[i >> 3] |= (uint8_t)(0x80u >> (i & 7));
}

/* ---- symbols: 01 +3, 00 +1, 10 -1, 11 -3 ------------------------------ */
int8_t m17_dibit_to_symbol(uint8_t d)
{
    static const int8_t map[4] = { +1, +3, -1, -3 };
    return map[d & 3u];
}

uint8_t m17_symbol_to_dibit(int8_t s)
{
    switch (s) { case 3: return 1; case 1: return 0; case -1: return 2; default: return 3; }
}

void m17_bits_to_symbols(const uint8_t *bits, size_t nbits, int8_t *syms)
{
    for (size_t i = 0; i + 1 < nbits; i += 2)
        syms[i / 2] = m17_dibit_to_symbol((uint8_t)((bits[i] << 1) | bits[i + 1]));
}

void m17_symbols_to_bits(const int8_t *syms, size_t nsym, uint8_t *bits)
{
    for (size_t i = 0; i < nsym; i++) {
        uint8_t d = m17_symbol_to_dibit(syms[i]);
        bits[2 * i] = d >> 1;
        bits[2 * i + 1] = d & 1u;
    }
}

void m17_sync_symbols(uint16_t word, int8_t out[8])
{
    for (int i = 0; i < 8; i++) out[i] = m17_dibit_to_symbol((uint8_t)((word >> (14 - 2 * i)) & 3u));
}
