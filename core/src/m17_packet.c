/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 The DM32-M17-Link Authors
 * Packet data, data type specifier, PRBS9/BERT receiver, META helpers. */
#include "m17link/m17.h"
#include <string.h>
#include <math.h>

/* ---- data type specifier: UTF-8 layout, 0 .. 2^21-1 ------------------ */
int m17_dts_encode(uint32_t v, uint8_t out[4])
{
    if (v < 0x80u) { out[0] = (uint8_t)v; return 1; }
    if (v < 0x800u) { out[0] = (uint8_t)(0xC0u | (v >> 6)); out[1] = (uint8_t)(0x80u | (v & 0x3Fu)); return 2; }
    if (v < 0x10000u) {
        out[0] = (uint8_t)(0xE0u | (v >> 12)); out[1] = (uint8_t)(0x80u | ((v >> 6) & 0x3Fu));
        out[2] = (uint8_t)(0x80u | (v & 0x3Fu)); return 3;
    }
    if (v < 0x200000u) {
        out[0] = (uint8_t)(0xF0u | (v >> 18)); out[1] = (uint8_t)(0x80u | ((v >> 12) & 0x3Fu));
        out[2] = (uint8_t)(0x80u | ((v >> 6) & 0x3Fu)); out[3] = (uint8_t)(0x80u | (v & 0x3Fu)); return 4;
    }
    return -1;
}

int m17_dts_decode(const uint8_t *in, size_t len, uint32_t *value)
{
    if (len < 1) return -1;
    uint8_t b0 = in[0];
    int n; uint32_t v; uint32_t min;
    if (b0 < 0x80u) { *value = b0; return 1; }
    else if ((b0 & 0xE0u) == 0xC0u) { n = 2; v = b0 & 0x1Fu; min = 0x80u; }
    else if ((b0 & 0xF0u) == 0xE0u) { n = 3; v = b0 & 0x0Fu; min = 0x800u; }
    else if ((b0 & 0xF8u) == 0xF0u) { n = 4; v = b0 & 0x07u; min = 0x10000u; }
    else return -1;
    if (len < (size_t)n) return -1;
    for (int i = 1; i < n; i++) {
        if ((in[i] & 0xC0u) != 0x80u) return -1;
        v = (v << 6) | (in[i] & 0x3Fu);
    }
    if (v < min) return -1; /* overlong */
    *value = v;
    return n;
}

/* ---- packet split / reassembly ------------------------------------------ */
int m17_packet_split(const uint8_t *data, size_t len,
                     uint8_t chunks[M17_PACKET_MAX_FRAMES][M17_PACKET_CHUNK],
                     bool eof[M17_PACKET_MAX_FRAMES], uint8_t counter[M17_PACKET_MAX_FRAMES])
{
    if (len < 1 || len > M17_PACKET_MAX_DATA) return -1;
    uint8_t buf[M17_PACKET_MAX_FRAMES * M17_PACKET_CHUNK];
    memset(buf, 0, sizeof buf);
    memcpy(buf, data, len);
    uint16_t crc = m17_crc16(data, len);
    buf[len] = (uint8_t)(crc >> 8);
    buf[len + 1] = (uint8_t)crc;
    size_t total = len + 2;
    int nf = (int)((total + 24) / 25);
    for (int i = 0; i < nf; i++) {
        memcpy(chunks[i], buf + 25 * i, 25);
        bool last = i == nf - 1;
        eof[i] = last;
        counter[i] = last ? (uint8_t)(total - 25u * (size_t)i) : (uint8_t)i;
    }
    return nf;
}

void m17_packet_rx_reset(m17_packet_rx_t *p) { memset(p, 0, sizeof *p); }

bool m17_packet_rx_push(m17_packet_rx_t *p, const m17_packet_frame_t *f)
{
    if (p->complete || p->error) return p->complete;
    if (!f->eof) {
        if (f->counter != p->next || p->len + 25 > sizeof p->buf) { p->error = true; return false; }
        memcpy(p->buf + p->len, f->chunk, 25);
        p->len += 25; p->next++;
        if (p->next >= M17_PACKET_MAX_FRAMES) { p->error = true; }
        return false;
    }
    if (f->counter < 1 || f->counter > 25) { p->error = true; return false; }
    memcpy(p->buf + p->len, f->chunk, f->counter);
    p->len += f->counter;
    p->complete = true;
    p->crc_ok = p->len >= 3 && m17_crc16(p->buf, p->len) == 0;
    return true;
}

size_t m17_packet_rx_data_len(const m17_packet_rx_t *p) { return p->len >= 2 ? p->len - 2 : 0; }

/* ---- PRBS9: x^9 + x^5 + 1, output = feedback bit (M17 LFSR) ------------- */
void m17_prbs9_init(m17_prbs9_t *p) { p->state = 1; }

uint8_t m17_prbs9_next(m17_prbs9_t *p)
{
    uint8_t b = (uint8_t)(((p->state >> 8) ^ (p->state >> 4)) & 1u);
    p->state = (uint16_t)(((p->state << 1) | b) & 0x1FFu);
    return b;
}

void m17_bert_rx_init(m17_bert_rx_t *b) { memset(b, 0, sizeof *b); }

void m17_bert_rx_push(m17_bert_rx_t *b, uint8_t bit)
{
    bit &= 1u;
    uint8_t expect = (uint8_t)(((b->lfsr >> 8) ^ (b->lfsr >> 4)) & 1u);
    if (!b->synced) {
        /* self-synchronising: shift the received bit in */
        if (bit != expect) b->good_run = 0; else b->good_run++;
        b->lfsr = (uint16_t)(((b->lfsr << 1) | bit) & 0x1FFu);
        if (b->good_run >= 18) {
            b->synced = true;
            memset(b->window, 0, sizeof b->window);
            b->win_pos = b->win_fill = b->win_errors = 0;
        }
        return;
    }
    /* free running: compare against generator output */
    uint8_t err = bit != expect;
    b->lfsr = (uint16_t)(((b->lfsr << 1) | expect) & 0x1FFu);
    b->bits_counted++;
    b->errors_counted += err;
    if (b->win_fill == 128) b->win_errors -= b->window[b->win_pos];
    else b->win_fill++;
    b->window[b->win_pos] = err;
    b->win_errors += err;
    b->win_pos = (b->win_pos + 1) & 127;
    if (b->win_errors >= 25) {
        /* lose sync; bits of this window stay counted, per G.2 later ones not */
        b->synced = false; b->good_run = 0; b->resyncs++;
    }
}

/* ---- META: GNSS ------------------------------------------------------- */
static int32_t s24(uint32_t v) { return (v & 0x800000u) ? (int32_t)(v | 0xFF000000u) : (int32_t)v; }

void m17_meta_gnss_decode(const uint8_t m[14], m17_gnss_t *g)
{
    g->source = m[0] >> 4; g->station_type = m[0] & 15u;
    g->validity = m[1] >> 4;
    g->radius_log2 = (m[1] >> 1) & 7u;
    g->bearing = (uint16_t)(((m[1] & 1u) << 8) | m[2]);
    g->lat_deg = s24(((uint32_t)m[3] << 16) | ((uint32_t)m[4] << 8) | m[5]) * 90.0 / 8388607.0;
    g->lon_deg = s24(((uint32_t)m[6] << 16) | ((uint32_t)m[7] << 8) | m[8]) * 180.0 / 8388607.0;
    g->alt_m = (((uint32_t)m[9] << 8) | m[10]) * 0.5 - 500.0;
    g->speed_kmh = ((((uint32_t)m[11]) << 4) | (m[12] >> 4)) * 0.5;
}

void m17_meta_gnss_encode(const m17_gnss_t *g, uint8_t m[14])
{
    memset(m, 0, 14);
    m[0] = (uint8_t)((g->source << 4) | (g->station_type & 15u));
    m[1] = (uint8_t)((g->validity << 4) | ((g->radius_log2 & 7u) << 1) | ((g->bearing >> 8) & 1u));
    m[2] = (uint8_t)g->bearing;
    int32_t lat = (int32_t)lround(g->lat_deg / 90.0 * 8388607.0);
    int32_t lon = (int32_t)lround(g->lon_deg / 180.0 * 8388607.0);
    m[3] = (uint8_t)(lat >> 16); m[4] = (uint8_t)(lat >> 8); m[5] = (uint8_t)lat;
    m[6] = (uint8_t)(lon >> 16); m[7] = (uint8_t)(lon >> 8); m[8] = (uint8_t)lon;
    long alt = lround((g->alt_m + 500.0) * 2.0);
    if (alt < 0) alt = 0;
    if (alt > 65535) alt = 65535;
    m[9] = (uint8_t)(alt >> 8); m[10] = (uint8_t)alt;
    long sp = lround(g->speed_kmh * 2.0);
    if (sp < 0) sp = 0;
    if (sp > 4095) sp = 4095;
    m[11] = (uint8_t)(sp >> 4); m[12] = (uint8_t)((sp & 15) << 4);
}

/* ---- META: text ------------------------------------------------------- */
void m17_meta_text_reset(m17_meta_text_t *t) { memset(t, 0, sizeof *t); }

bool m17_meta_text_push(m17_meta_text_t *t, const uint8_t meta[14])
{
    uint8_t cb = meta[0];
    if (cb == 0) return false;
    uint8_t need = cb >> 4, blk = cb & 15u;
    int idx = blk == 1 ? 0 : blk == 2 ? 1 : blk == 4 ? 2 : blk == 8 ? 3 : -1;
    if (idx < 0 || !(need & blk)) return false;
    if (t->need && t->need != need) m17_meta_text_reset(t);
    t->need = need;
    memcpy(t->text + 13 * idx, meta + 1, 13);
    t->have |= blk;
    if (t->have == t->need) {
        int n = 0; while (n < 4 && (need >> n & 1u)) n++;
        size_t len = (size_t)n * 13;
        t->text[len] = '\0';
        while (len && t->text[len - 1] == ' ') t->text[--len] = '\0';
        return true;
    }
    return false;
}
