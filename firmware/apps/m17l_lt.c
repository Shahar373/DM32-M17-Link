/* SPDX-License-Identifier: MIT */
/* M17Link RF Link Tester (m17l_lt.h) */
#include "m17l_lt.h"

#include <limits.h>
#include <stdio.h>
#include <string.h>

static void put32(uint8_t *p, uint32_t v) { p[0] = (uint8_t)(v >> 24); p[1] = (uint8_t)(v >> 16); p[2] = (uint8_t)(v >> 8); p[3] = (uint8_t)v; }
static uint32_t get32(const uint8_t *p) { return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3]; }

/* PRBS-9 (x^9 + x^5 + 1), as M17's BERT, seeded from the sequence number (never all zeros) */
static void prbs9(uint8_t seed, uint8_t *out, unsigned n)
{
    uint16_t s = (uint16_t)(seed | 0x100u);
    for (unsigned i = 0; i < n; i++) {
        uint8_t b = 0;
        for (unsigned k = 0; k < 8; k++) {
            uint16_t bit = (uint16_t)(((s >> 8) ^ (s >> 4)) & 1u);
            s = (uint16_t)((((unsigned)s << 1) | bit) & 0x1FFu);
            b = (uint8_t)((b << 1) | bit);
        }
        out[i] = b;
    }
}

bool m17l_lt_build(m17l_vd_msg_t *m, uint32_t seq, uint32_t tx_ms, uint8_t payload)
{
    if (payload > M17L_LT_PAYLOAD_MAX)
        return false;
    memset(m, 0, sizeof *m);
    m->type = M17L_VD_LINKTEST;
    m->id = (uint16_t)seq;
    put32(m->body, seq);
    put32(m->body + 4, tx_ms);
    m->body[8] = (uint8_t)seq;
    prbs9((uint8_t)seq, m->body + 9, payload);
    m->len = (uint8_t)(9 + payload);
    return true;
}

uint32_t m17l_lt_pattern_errors(const m17l_vd_msg_t *m, uint32_t *bits)
{
    uint8_t ref[M17L_LT_PAYLOAD_MAX];
    unsigned n = m->len > 9 ? m->len - 9u : 0u;
    uint32_t e = 0;
    if (n > M17L_LT_PAYLOAD_MAX)
        n = M17L_LT_PAYLOAD_MAX;
    prbs9(m->body[8], ref, n);
    for (unsigned i = 0; i < n; i++) {
        uint8_t x = (uint8_t)(ref[i] ^ m->body[9 + i]);
        while (x) {
            e += x & 1u;
            x >>= 1;
        }
    }
    *bits = 8u * n;
    return e;
}

void m17l_lt_reset_rx(m17l_lt_t *t)
{
    memset(&t->peer, 0, sizeof t->peer);
    t->peer.rssi_min = INT16_MAX;
    t->peer.rssi_max = INT16_MIN;
    t->foreign = 0;
    t->voice_frames = t->voice_lost = 0;
}

void m17l_lt_init(m17l_lt_t *t, const m17l_lt_ops_t *ops)
{
    memset(t, 0, sizeof *t);
    if (ops != NULL)
        t->ops = *ops;
    m17l_lt_reset_rx(t);
}

bool m17l_lt_start(m17l_lt_t *t, const m17l_lt_config_t *cfg, bool confirmed, uint32_t now_ms)
{
    if (!confirmed || cfg == NULL || t->state == M17L_LT_RUNNING || cfg->dst == 0 || cfg->count == 0 ||
        cfg->count > M17L_LT_MAX_COUNT || cfg->interval_ms < M17L_LT_MIN_INTERVAL_MS ||
        cfg->payload > M17L_LT_PAYLOAD_MAX || (uint64_t)cfg->count * cfg->interval_ms > M17L_LT_MAX_RUN_MS ||
        t->ops.send_packet == NULL || t->ops.own == NULL || t->ops.own(t->ops.ctx) == 0)
        return false;
    t->cfg = *cfg;
    t->state = M17L_LT_RUNNING;
    t->start_ms = now_ms;
    t->next_ms = now_ms;
    t->seq = t->sent = t->refused = t->echoes = 0;
    t->rtt_min = UINT32_MAX;
    t->rtt_max = 0;
    t->rtt_sum = 0;
    memset(t->rtt_seq, 0xFF, sizeof t->rtt_seq);
    return true;
}

void m17l_lt_stop(m17l_lt_t *t)
{
    if (t->state == M17L_LT_RUNNING)
        t->state = M17L_LT_STOPPED;
}

void m17l_lt_tick(m17l_lt_t *t, uint32_t now_ms)
{
    if (t->respond && (int32_t)(now_ms - t->respond_until) >= 0)
        t->respond = false;
    if (t->state != M17L_LT_RUNNING)
        return;
    if (t->seq >= t->cfg.count || (uint32_t)(now_ms - t->start_ms) > M17L_LT_MAX_RUN_MS + t->cfg.interval_ms) {
        t->state = M17L_LT_DONE;
        return;
    }
    if ((int32_t)(now_ms - t->next_ms) < 0)
        return;
    m17l_vd_msg_t m;
    uint8_t enc[M17L_VD_MSG_MAX];
    m17l_lt_build(&m, t->seq, now_ms, t->cfg.payload);
    size_t n = m17l_vd_encode(&m, enc);
    /* recorded before the send: an echo may come back before send_packet returns (it does in simulation) */
    t->rtt_seq[t->seq % M17L_LT_RTT_SLOTS] = t->seq;
    t->rtt_tx[t->seq % M17L_LT_RTT_SLOTS] = now_ms;
    uint32_t tok = n != 0 ? t->ops.send_packet(t->ops.ctx, t->cfg.dst, 0x00, enc, n) : 0;
    if (tok != 0) {
        t->sent++;
    } else {
        t->rtt_seq[t->seq % M17L_LT_RTT_SLOTS] = UINT32_MAX;
        t->refused++;           /* busy channel, TX inhibit, ...: counted, not retried */
    }
    t->seq++;
    t->next_ms = now_ms + t->cfg.interval_ms;
}

bool m17l_lt_respond(m17l_lt_t *t, bool on, bool confirmed, uint32_t now_ms)
{
    if (!on) {
        t->respond = false;
        return true;
    }
    if (!confirmed || t->ops.send_packet == NULL || t->ops.own == NULL || t->ops.own(t->ops.ctx) == 0)
        return false;
    t->respond = true;
    t->respond_until = now_ms + M17L_LT_RESPOND_MS;
    t->echoes_sent = t->echoes_refused = t->echoes_limited = 0;
    t->last_echo_ms = now_ms - M17L_LT_ECHO_SPACING_MS;
    return true;
}

static void account(m17l_lt_peer_t *p, uint32_t seq, uint32_t *reordered_or_dup)
{
    (void)reordered_or_dup;
    if (p->received == 0) {
        p->first_seq = p->max_seq = seq;
        p->received = 1;
        return;
    }
    if (seq > p->max_seq) {
        p->lost += seq - p->max_seq - 1u;
        p->max_seq = seq;
        p->received++;
    } else if (seq == p->max_seq) {
        p->dups++;
    } else if (p->lost > 0 && seq >= p->first_seq) {
        p->lost--;               /* a late one fills a gap */
        p->reordered++;
        p->received++;
    } else {
        p->dups++;
    }
}

bool m17l_lt_rx(m17l_lt_t *t, uint64_t src, uint64_t dst, const m17l_vd_msg_t *m, int16_t rssi_dbm, int32_t ferr_hz,
                uint32_t now_ms)
{
    uint64_t me = t->ops.own != NULL ? t->ops.own(t->ops.ctx) : 0;

    if (m->type == M17L_VD_ECHO) {
        if (m->len != 12 || dst != me || me == 0)
            return true;
        uint32_t seq = get32(m->body), sent = get32(m->body + 4);
        unsigned i = seq % M17L_LT_RTT_SLOTS;
        if (t->rtt_seq[i] == seq && t->rtt_tx[i] == sent) {
            uint32_t rtt = now_ms - sent;
            t->rtt_seq[i] = UINT32_MAX;
            t->echoes++;
            t->rtt_sum += rtt;
            if (rtt < t->rtt_min) t->rtt_min = rtt;
            if (rtt > t->rtt_max) t->rtt_max = rtt;
        }
        return true;
    }
    if (m->type != M17L_VD_LINKTEST || m->len < 9)
        return false;
    m17l_lt_peer_t *p = &t->peer;
    if (p->src == 0)
        p->src = src;
    if (p->src != src) {
        t->foreign++;
        return true;
    }
    uint32_t seq = get32(m->body), bits;
    uint32_t before = p->received;
    uint32_t errs = m17l_lt_pattern_errors(m, &bits);     /* this packet's: also reported in the echo */
    account(p, seq, NULL);
    if (p->received != before) {
        p->bit_errors += errs;
        p->bits += bits;
        p->payload_bytes += bits / 8u;
        if (p->first_ms == 0 && before == 0)
            p->first_ms = now_ms;
        p->last_ms = now_ms;
        if (rssi_dbm != M17L_LT_NO_RSSI) {
            p->rssi_sum += rssi_dbm;
            p->rssi_n++;
            if (rssi_dbm < p->rssi_min) p->rssi_min = rssi_dbm;
            if (rssi_dbm > p->rssi_max) p->rssi_max = rssi_dbm;
        }
        if (ferr_hz != INT32_MIN) {
            p->ferr_sum += ferr_hz;
            p->ferr_n++;
        }
    }
    if (t->respond && (int32_t)(now_ms - t->respond_until) >= 0)
        t->respond = false;
    if (t->respond && me != 0 && dst == me && t->ops.send_packet != NULL &&
        (t->echoes_sent >= M17L_LT_MAX_ECHOES || (uint32_t)(now_ms - t->last_echo_ms) < M17L_LT_ECHO_SPACING_MS)) {
        t->echoes_limited++;
    } else if (t->respond && me != 0 && dst == me && t->ops.send_packet != NULL) {
        t->last_echo_ms = now_ms;
        m17l_vd_msg_t e;
        uint8_t enc[M17L_VD_MSG_MAX];
        memset(&e, 0, sizeof e);
        e.type = M17L_VD_ECHO;
        e.id = (uint16_t)seq;
        memcpy(e.body, m->body, 8);
        int16_t r = rssi_dbm;
        e.body[8] = (uint8_t)((uint16_t)r >> 8);
        e.body[9] = (uint8_t)r;
        uint16_t ec = errs > 0xFFFFu ? 0xFFFFu : (uint16_t)errs;
        e.body[10] = (uint8_t)(ec >> 8);
        e.body[11] = (uint8_t)ec;
        e.len = 12;
        size_t n = m17l_vd_encode(&e, enc);
        if (n != 0 && t->ops.send_packet(t->ops.ctx, src, 0x00, enc, n) != 0)
            t->echoes_sent++;
        else
            t->echoes_refused++;
    }
    return true;
}

void m17l_lt_voice_frame(m17l_lt_t *t, bool lost)
{
    if (lost)
        t->voice_lost++;
    else
        t->voice_frames++;
}

void m17l_lt_report(const m17l_lt_t *t, m17l_lt_report_t *r)
{
    const m17l_lt_peer_t *p = &t->peer;
    memset(r, 0, sizeof *r);
    r->sent = t->sent;
    r->refused = t->refused;
    r->echoes = t->echoes;
    r->received = p->received;
    r->lost = p->lost;
    r->dups = p->dups;
    r->reordered = p->reordered;
    uint64_t expected = (uint64_t)p->received + p->lost;
    r->per_ppm = expected ? (uint32_t)((uint64_t)p->lost * 1000000u / expected) : 0;
    r->bits = p->bits;
    r->bit_errors = p->bit_errors;
    uint32_t span = p->last_ms - p->first_ms;
    r->goodput_bps = span > 0 ? (uint32_t)((p->bits - p->bit_errors) * 1000u / span) : 0;
    if (p->rssi_n) {
        r->rssi_avg = p->rssi_sum / (int32_t)p->rssi_n;
        r->rssi_min = p->rssi_min;
        r->rssi_max = p->rssi_max;
    } else {
        r->rssi_avg = r->rssi_min = r->rssi_max = M17L_LT_NO_RSSI;
    }
    r->ferr_valid = p->ferr_n != 0;
    r->ferr_avg_hz = p->ferr_n ? p->ferr_sum / (int32_t)p->ferr_n : 0;
    r->rtt_valid = t->echoes != 0;
    if (r->rtt_valid) {
        r->rtt_min_ms = t->rtt_min;
        r->rtt_max_ms = t->rtt_max;
        r->rtt_avg_ms = (uint32_t)(t->rtt_sum / t->echoes);
    }
    r->voice_frames = t->voice_frames;
    r->voice_lost = t->voice_lost;
    uint32_t vf = t->voice_frames + t->voice_lost;
    r->continuity_ppm = vf ? (uint32_t)((uint64_t)t->voice_frames * 1000000u / vf) : 0;
}

size_t m17l_lt_report_text(const m17l_lt_report_t *r, char *out, size_t cap)
{
    char rssi[80], ferr[24], rtt[80], cont[24];
    if (r->rssi_avg == M17L_LT_NO_RSSI)
        snprintf(rssi, sizeof rssi, "-\nlt.rssi_min=-\nlt.rssi_max=-");
    else
        snprintf(rssi, sizeof rssi, "%ld\nlt.rssi_min=%ld\nlt.rssi_max=%ld", (long)r->rssi_avg, (long)r->rssi_min,
                 (long)r->rssi_max);
    if (r->ferr_valid)
        snprintf(ferr, sizeof ferr, "%ld", (long)r->ferr_avg_hz);
    else
        snprintf(ferr, sizeof ferr, "-");
    if (r->rtt_valid)
        snprintf(rtt, sizeof rtt, "%lu\nlt.rtt_min_ms=%lu\nlt.rtt_max_ms=%lu", (unsigned long)r->rtt_avg_ms,
                 (unsigned long)r->rtt_min_ms, (unsigned long)r->rtt_max_ms);
    else
        snprintf(rtt, sizeof rtt, "-\nlt.rtt_min_ms=-\nlt.rtt_max_ms=-");
    if (r->voice_frames + r->voice_lost)
        snprintf(cont, sizeof cont, "%lu", (unsigned long)r->continuity_ppm);
    else
        snprintf(cont, sizeof cont, "-");
    int n = snprintf(out, cap,
                     "lt.sent=%lu\nlt.refused=%lu\nlt.received=%lu\nlt.lost=%lu\nlt.dups=%lu\nlt.reordered=%lu\n"
                     "lt.per_ppm=%lu\nlt.bits=%lu\nlt.bit_errors=%lu\nlt.goodput_bps=%lu\nlt.rssi_avg=%s\n"
                     "lt.ferr_hz=%s\nlt.echoes=%lu\nlt.rtt_avg_ms=%s\nlt.voice_frames=%lu\nlt.voice_lost=%lu\n"
                     "lt.continuity_ppm=%s\n",
                     (unsigned long)r->sent, (unsigned long)r->refused, (unsigned long)r->received,
                     (unsigned long)r->lost, (unsigned long)r->dups, (unsigned long)r->reordered,
                     (unsigned long)r->per_ppm, (unsigned long)(r->bits > 0xFFFFFFFFu ? 0xFFFFFFFFu : r->bits),
                     (unsigned long)(r->bit_errors > 0xFFFFFFFFu ? 0xFFFFFFFFu : r->bit_errors),
                     (unsigned long)r->goodput_bps, rssi, ferr, (unsigned long)r->echoes, rtt,
                     (unsigned long)r->voice_frames, (unsigned long)r->voice_lost, cont);
    return n < 0 || (size_t)n >= cap ? 0 : (size_t)n;
}
