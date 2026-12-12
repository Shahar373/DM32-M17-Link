/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 The DM32-M17-Link Authors
 * LSF / stream / packet / BERT frame coding (M17 2.2.0 chapter 2). */
#include "m17link/m17.h"
#include <string.h>

static void finish_frame(uint16_t sync, const uint8_t type3[M17_PAYLOAD_BITS],
                         uint8_t frame[M17_FRAME_BITS], m17_stages_t *st)
{
    uint8_t t4[M17_PAYLOAD_BITS];
    m17_interleave(type3, t4);
    if (st) memcpy(st->type4, t4, sizeof t4);
    m17_randomize(t4);
    if (st) memcpy(st->randomized, t4, sizeof t4);
    for (int i = 0; i < 16; i++) frame[i] = (sync >> (15 - i)) & 1u;
    memcpy(frame + 16, t4, M17_PAYLOAD_BITS);
}

static void record_t12(m17_stages_t *st, const uint8_t *t1, size_t n1, const uint8_t *t2, size_t n2,
                       const uint8_t *t3)
{
    if (!st) return;
    memcpy(st->type1, t1, n1); st->n_type1 = n1;
    memcpy(st->type2, t2, n2); st->n_type2 = n2;
    memcpy(st->type3, t3, M17_PAYLOAD_BITS);
}

void m17_encode_lsf(const uint8_t lsf[M17_LSF_BYTES], uint8_t frame[M17_FRAME_BITS], m17_stages_t *st)
{
    uint8_t t1[240], t2[488], t3[M17_PAYLOAD_BITS];
    m17_bytes_to_bits(lsf, 240, t1);
    m17_conv_encode(t1, 240, t2);
    m17_puncture(t2, 488, M17_PUNCT_P1, t3);
    record_t12(st, t1, 240, t2, 488, t3);
    finish_frame(M17_SYNC_LSF, t3, frame, st);
}

void m17_lich_from_lsf(const uint8_t lsf[M17_LSF_BYTES], uint8_t cnt, uint8_t lich[M17_LICH_BYTES])
{
    cnt %= 6;
    memcpy(lich, lsf + 5 * cnt, 5);
    lich[5] = (uint8_t)(cnt << 5);
}

static void lich_encode(const uint8_t lich[6], uint8_t out[96])
{
    uint8_t lbits[48];
    m17_bytes_to_bits(lich, 48, lbits);
    for (int w = 0; w < 4; w++) {
        uint16_t d = 0;
        for (int i = 0; i < 12; i++) d = (uint16_t)((d << 1) | lbits[12 * w + i]);
        uint32_t cw = m17_golay24_encode(d);
        for (int i = 0; i < 24; i++) out[24 * w + i] = (cw >> (23 - i)) & 1u;
    }
}

void m17_encode_stream(const uint8_t lich[M17_LICH_BYTES], uint16_t fn,
                       const uint8_t payload[M17_STREAM_PAYLOAD],
                       uint8_t frame[M17_FRAME_BITS], m17_stages_t *st)
{
    uint8_t comb[M17_PAYLOAD_BITS], bytes[18], t1[144], t2[296], t3[272];
    lich_encode(lich, comb);
    bytes[0] = (uint8_t)(fn >> 8); bytes[1] = (uint8_t)fn;
    memcpy(bytes + 2, payload, 16);
    m17_bytes_to_bits(bytes, 144, t1);
    m17_conv_encode(t1, 144, t2);
    m17_puncture(t2, 296, M17_PUNCT_P2, t3);
    memcpy(comb + 96, t3, 272);
    if (st) {
        memcpy(st->lich_encoded, comb, 96);
        memcpy(st->type1, t1, 144); st->n_type1 = 144;
        memcpy(st->type2, t2, 296); st->n_type2 = 296;
        memcpy(st->type3, comb, M17_PAYLOAD_BITS); /* combined type 2/3 */
    }
    finish_frame(M17_SYNC_STREAM, comb, frame, st);
}

void m17_encode_packet_frame(const uint8_t chunk[M17_PACKET_CHUNK], bool eof, uint8_t counter,
                             uint8_t frame[M17_FRAME_BITS], m17_stages_t *st)
{
    uint8_t bytes[26], t1[206], t2[420], t3[M17_PAYLOAD_BITS];
    memcpy(bytes, chunk, 25);
    bytes[25] = (uint8_t)((eof ? 0x80u : 0u) | ((counter & 0x1Fu) << 2));
    m17_bytes_to_bits(bytes, 206, t1);
    m17_conv_encode(t1, 206, t2);
    m17_puncture(t2, 420, M17_PUNCT_P3, t3);
    record_t12(st, t1, 206, t2, 420, t3);
    finish_frame(M17_SYNC_PACKET, t3, frame, st);
}

void m17_encode_bert_frame(const uint8_t type1[M17_BERT_BITS], uint8_t frame[M17_FRAME_BITS], m17_stages_t *st)
{
    uint8_t t2[402], t3[369];
    m17_conv_encode(type1, 197, t2);
    m17_puncture(t2, 402, M17_PUNCT_P2, t3); /* 369 bits, last discarded */
    record_t12(st, type1, 197, t2, 402, t3);
    finish_frame(M17_SYNC_BERT, t3, frame, st);
}

void m17_preamble_symbols(bool bert, int8_t out[M17_FRAME_SYMBOLS])
{
    for (int i = 0; i < M17_FRAME_SYMBOLS; i++)
        out[i] = (int8_t)(((i & 1) == 0) == !bert ? 3 : -3);
}

void m17_eot_symbols(int8_t out[M17_FRAME_SYMBOLS])
{
    for (int i = 0; i < M17_FRAME_SYMBOLS; i += 8) m17_sync_symbols(M17_EOT_WORD, out + i);
}

/* ---- decode ---------------------------------------------------------- */
void m17_payload_soft_prepare(const uint16_t onair[M17_PAYLOAD_BITS], uint16_t soft[M17_PAYLOAD_BITS])
{
    uint16_t tmp[M17_PAYLOAD_BITS];
    memcpy(tmp, onair, sizeof tmp);
    m17_derandomize_soft(tmp);
    m17_deinterleave_soft(tmp, soft);
}

uint16_t m17_frame_bits_to_soft(const uint8_t frame[M17_FRAME_BITS], uint16_t soft[M17_PAYLOAD_BITS])
{
    uint16_t sync = 0, onair[M17_PAYLOAD_BITS];
    for (int i = 0; i < 16; i++) sync = (uint16_t)((sync << 1) | (frame[i] & 1u));
    for (int i = 0; i < M17_PAYLOAD_BITS; i++) onair[i] = frame[16 + i] ? 0xFFFFu : 0u;
    m17_payload_soft_prepare(onair, soft);
    return sync;
}

/* depuncture + viterbi + count corrected type-3 hard bits */
static void conv_decode(const uint16_t *t3soft, size_t n3, m17_punct_t p, size_t n1,
                        uint8_t *out, m17_fec_stats_t *fs)
{
    uint16_t t2[512];
    size_t n2 = 2 * (n1 + 4);
    m17_depuncture_soft(t3soft, n3, p, t2, n2);
    uint32_t metric = m17_viterbi_decode_soft(t2, n1, out);
    if (fs) {
        uint8_t re2[512], re3[512];
        m17_conv_encode(out, n1, re2);
        size_t k = m17_puncture(re2, n2, p, re3);
        int diff = 0;
        for (size_t i = 0; i < n3 && i < k; i++) diff += re3[i] != (t3soft[i] >= 0x8000u);
        fs->viterbi_metric = metric;
        fs->corrected_bits = diff;
    }
}

bool m17_decode_lsf(const uint16_t soft[M17_PAYLOAD_BITS], uint8_t lsf[M17_LSF_BYTES], m17_fec_stats_t *fs)
{
    uint8_t t1[240];
    conv_decode(soft, M17_PAYLOAD_BITS, M17_PUNCT_P1, 240, t1, fs);
    m17_bits_to_bytes(t1, 240, lsf);
    return m17_crc16(lsf, M17_LSF_BYTES) == 0;
}

void m17_decode_stream(const uint16_t soft[M17_PAYLOAD_BITS], m17_stream_frame_t *f)
{
    uint8_t lbits[48];
    f->lich_ok = true; f->lich_errors = 0;
    for (int w = 0; w < 4; w++) {
        int e;
        uint16_t d = m17_golay24_decode_soft(soft + 24 * w, &e);
        if (e < 0) { f->lich_ok = false; f->lich_errors = -1; }
        else if (f->lich_errors >= 0) f->lich_errors += e;
        for (int i = 0; i < 12; i++) lbits[12 * w + i] = (d >> (11 - i)) & 1u;
    }
    m17_bits_to_bytes(lbits, 48, f->lich);
    f->lich_cnt = f->lich[5] >> 5;
    if (f->lich_cnt > 5) f->lich_ok = false;
    uint8_t t1[144], bytes[18];
    conv_decode(soft + 96, 272, M17_PUNCT_P2, 144, t1, &f->fec);
    m17_bits_to_bytes(t1, 144, bytes);
    f->fn = (uint16_t)((bytes[0] << 8) | bytes[1]);
    memcpy(f->payload, bytes + 2, 16);
}

void m17_decode_packet_frame(const uint16_t soft[M17_PAYLOAD_BITS], m17_packet_frame_t *f)
{
    uint8_t t1[206], bytes[26];
    conv_decode(soft, M17_PAYLOAD_BITS, M17_PUNCT_P3, 206, t1, &f->fec);
    m17_bits_to_bytes(t1, 206, bytes);
    memcpy(f->chunk, bytes, 25);
    f->eof = (bytes[25] & 0x80u) != 0;
    f->counter = (bytes[25] >> 2) & 0x1Fu;
}

void m17_decode_bert_frame(const uint16_t soft[M17_PAYLOAD_BITS], uint8_t type1[M17_BERT_BITS], m17_fec_stats_t *fs)
{
    /* 368 received + the discarded 369th bit as an erasure */
    uint16_t t3[369];
    memcpy(t3, soft, M17_PAYLOAD_BITS * sizeof(uint16_t));
    t3[368] = M17_SOFT_ERASURE;
    conv_decode(t3, 369, M17_PUNCT_P2, 197, type1, fs);
}
