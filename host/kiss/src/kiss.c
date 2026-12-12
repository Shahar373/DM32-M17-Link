/* SPDX-License-Identifier: MIT */
#include "m17link/kiss.h"

#include <string.h>

size_t kiss_encode(uint8_t port, uint8_t cmd, const uint8_t *payload, size_t len,
                   uint8_t *out, size_t out_cap)
{
    if (port > 0x0F || cmd > 0x0F || (len && !payload) || !out)
        return 0;
    size_t o = 0;
#define PUT(b) do { if (o >= out_cap) return 0; out[o++] = (uint8_t)(b); } while (0)
    PUT(KISS_FEND);
    uint8_t type = (uint8_t)((port << 4) | cmd);
    /* type is escaped too: ports 0xC/0xD would otherwise produce FEND/FESC */
    if (type == KISS_FEND) { PUT(KISS_FESC); PUT(KISS_TFEND); }
    else if (type == KISS_FESC) { PUT(KISS_FESC); PUT(KISS_TFESC); }
    else PUT(type);
    for (size_t i = 0; i < len; i++) {
        uint8_t b = payload[i];
        if (b == KISS_FEND) { PUT(KISS_FESC); PUT(KISS_TFEND); }
        else if (b == KISS_FESC) { PUT(KISS_FESC); PUT(KISS_TFESC); }
        else PUT(b);
    }
    PUT(KISS_FEND);
#undef PUT
    return o;
}

void kiss_decoder_init(kiss_decoder_t *d)
{
    memset(d, 0, sizeof *d);
}

kiss_dec_result_t kiss_decoder_feed(kiss_decoder_t *d, const uint8_t *data, size_t n, size_t *used)
{
    size_t i = 0;
    kiss_dec_result_t r = KISS_DEC_NONE;
    d->frame_len = 0;
    while (i < n) {
        uint8_t b = data[i++];
        if (b == KISS_FEND) {
            if (d->in_frame) {
                if (d->escaped) {           /* FESC FEND: broken escape */
                    d->stats.bad_escape++;
                    d->discard = true;
                }
                if (d->discard) {
                    /* dropped frame already counted */
                } else if (d->len == 0) {
                    d->stats.empty++;
                } else {
                    d->frame_len = d->len;
                    d->stats.frames++;
                    r = KISS_DEC_FRAME;
                }
            }
            d->in_frame = true;
            d->escaped = false;
            d->discard = false;
            d->len = 0;
            if (r == KISS_DEC_FRAME)
                break;
            continue;
        }
        if (!d->in_frame) {
            d->stats.noise_bytes++;
            continue;
        }
        if (d->discard)
            continue;
        if (d->escaped) {
            d->escaped = false;
            if (b == KISS_TFEND) b = KISS_FEND;
            else if (b == KISS_TFESC) b = KISS_FESC;
            else { d->stats.bad_escape++; d->discard = true; continue; }
        } else if (b == KISS_FESC) {
            d->escaped = true;
            continue;
        }
        if (d->len >= KISS_MAX_FRAME) {
            d->stats.overflow++;
            d->discard = true;
            continue;
        }
        d->frame[d->len++] = b;
    }
    if (used) *used = i;
    return r;
}

uint16_t m17kiss_crc16(const uint8_t *data, size_t len)
{
    uint16_t crc = 0xFFFF;
    for (size_t i = 0; i < len; i++) {
        crc ^= (uint16_t)(data[i] << 8);
        for (int k = 0; k < 8; k++)
            crc = (crc & 0x8000) ? (uint16_t)((crc << 1) ^ 0x5935) : (uint16_t)(crc << 1);
    }
    return crc;
}

bool m17kiss_lsf_valid(const uint8_t *lsf, size_t len)
{
    return lsf && len == M17KISS_LSF_LEN && m17kiss_crc16(lsf, M17KISS_LSF_LEN) == 0;
}

bool m17kiss_lsf_is_stream(const uint8_t lsf[M17KISS_LSF_LEN])
{
    return (lsf[13] & 1) != 0;
}

void m17kiss_stream_frame_pack(const m17kiss_stream_frame_t *f, uint8_t out[M17KISS_STREAM_FRAME_LEN])
{
    memcpy(out, f->lich, 5);
    out[5] = (uint8_t)((f->lich_cnt & 7) << 5);
    uint16_t fn = (uint16_t)((f->fn & 0x7FFF) | (f->eos ? 0x8000 : 0));
    out[6] = (uint8_t)(fn >> 8);
    out[7] = (uint8_t)fn;
    memcpy(out + 8, f->payload, 16);
    uint16_t crc = m17kiss_crc16(out + 6, 18);
    out[24] = (uint8_t)(crc >> 8);
    out[25] = (uint8_t)crc;
}

bool m17kiss_stream_frame_parse(const uint8_t *data, size_t len, m17kiss_stream_frame_t *f)
{
    if (!data || !f || (len != M17KISS_STREAM_FRAME_LEN && len != M17KISS_STREAM_FRAME_LEN_LEGACY))
        return false;
    uint8_t cnt = data[5] >> 5;
    if (cnt > 5 || (data[5] & 0x1F))
        return false;
    memcpy(f->lich, data, 5);
    f->lich_cnt = cnt;
    uint16_t fn = (uint16_t)((data[6] << 8) | data[7]);
    f->fn = fn & 0x7FFF;
    f->eos = (fn & 0x8000) != 0;
    memcpy(f->payload, data + 8, 16);
    f->crc_present = (len == M17KISS_STREAM_FRAME_LEN);
    f->crc_ok = f->crc_present &&
        m17kiss_crc16(data + 6, 18) == (uint16_t)((data[24] << 8) | data[25]);
    return true;
}

size_t m17l_ctl_build(uint8_t opcode, uint8_t seq, const uint8_t *args, size_t args_len,
                      uint8_t *out, size_t out_cap)
{
    if (!out || (args_len && !args) || out_cap < M17L_CTL_HDR + args_len)
        return 0;
    out[0] = M17L_CTL_MAGIC0; out[1] = M17L_CTL_MAGIC1;
    out[2] = M17L_CTL_MAGIC2; out[3] = M17L_CTL_MAGIC3;
    out[4] = M17L_CTL_VERSION;
    out[5] = opcode;
    out[6] = seq;
    if (args_len)
        memcpy(out + M17L_CTL_HDR, args, args_len);
    return M17L_CTL_HDR + args_len;
}

bool m17l_ctl_parse(const uint8_t *p, size_t len, m17l_ctl_t *out)
{
    if (!p || !out || len < M17L_CTL_HDR)
        return false;
    if (p[0] != M17L_CTL_MAGIC0 || p[1] != M17L_CTL_MAGIC1 ||
        p[2] != M17L_CTL_MAGIC2 || p[3] != M17L_CTL_MAGIC3)
        return false;
    out->version = p[4];
    out->opcode = p[5];
    out->seq = p[6];
    out->args = p + M17L_CTL_HDR;
    out->args_len = len - M17L_CTL_HDR;
    return true;
}
