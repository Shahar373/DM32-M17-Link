/* SPDX-License-Identifier: MIT */
/*
 * M17Link KISS layer: standard KISS framing plus the M17 port map from
 * "M17 KISS Protocol" v0.1 (M17-Project/M17_KISS @ 86e9b5d3), and the
 * separately versioned M17Link control extension (docs/protocol/KISS_INTERFACE.md).
 *
 * Freestanding C11: no heap, no libc beyond memcpy/memset, bounded buffers.
 * The same file is meant to build for the host and for the DM32 firmware.
 */
#ifndef M17LINK_KISS_H
#define M17LINK_KISS_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* Inside a RadioFoundry firmware image (which defines CONFIG_M17LINK_KISS for every unit) the APRS TNC already owns
 * the kiss_* names, so the generic codec gets an m17l_ prefix there. Host builds keep the plain exported names. */
#ifdef CONFIG_M17LINK_KISS
#define kiss_encode		m17l_kiss_encode
#define kiss_decoder_init	m17l_kiss_decoder_init
#define kiss_decoder_feed	m17l_kiss_decoder_feed
#endif

#ifdef __cplusplus
extern "C" {
#endif

/* --- standard KISS bytes ------------------------------------------------ */
#define KISS_FEND  0xC0
#define KISS_FESC  0xDB
#define KISS_TFEND 0xDC
#define KISS_TFESC 0xDD

/* commands (low nibble of the type byte) */
#define KISS_CMD_DATA        0x0
#define KISS_CMD_TXDELAY     0x1
#define KISS_CMD_P           0x2
#define KISS_CMD_SLOTTIME    0x3
#define KISS_CMD_TXTAIL      0x4
#define KISS_CMD_FULLDUPLEX  0x5
#define KISS_CMD_SETHARDWARE 0x6
#define KISS_TYPE_RETURN     0xFF

/* M17 KISS v0.1 port map */
#define M17KISS_PORT_PACKET_BASIC 0
#define M17KISS_PORT_PACKET_FULL  1
#define M17KISS_PORT_STREAM       2

#define M17KISS_LSF_LEN           30
#define M17KISS_STREAM_FRAME_LEN  26   /* LICH 5 + cnt 1 + FN 2 + payload 16 + CRC 2 */
#define M17KISS_STREAM_FRAME_LEN_LEGACY 24 /* Mobilinkd style, accepted on input only */
#define M17KISS_BASIC_MAX         823
#define M17KISS_FULL_MAX          (M17KISS_LSF_LEN + 825)

/* Largest unescaped frame we accept (type byte + payload). Port 1 maximum
 * is 1 + 855 bytes; leave headroom for the control extension. */
#define KISS_MAX_FRAME 1024

/* --- encoder -------------------------------------------------------------- */
/* Encode one frame: FEND type escaped(payload) FEND.
 * Returns bytes written or 0 if out_cap is too small or args invalid.
 * Worst case output size is 3 + 2*len + 1. */
size_t kiss_encode(uint8_t port, uint8_t cmd, const uint8_t *payload, size_t len,
                   uint8_t *out, size_t out_cap);
#define KISS_ENCODED_MAX(len) (2u * (size_t)(len) + 4u)

/* --- incremental decoder -------------------------------------------------- */
typedef enum {
    KISS_DEC_NONE = 0,     /* need more bytes */
    KISS_DEC_FRAME = 1,    /* a frame is available in dec->frame / frame_len */
} kiss_dec_result_t;

typedef struct {
    uint32_t frames;        /* complete frames delivered */
    uint32_t empty;         /* back-to-back FENDs (ignored, normal) */
    uint32_t overflow;      /* frames dropped because longer than KISS_MAX_FRAME */
    uint32_t bad_escape;    /* FESC followed by something other than TFEND/TFESC */
    uint32_t noise_bytes;   /* bytes outside any frame (before first FEND) */
} kiss_dec_stats_t;

typedef struct {
    uint8_t frame[KISS_MAX_FRAME]; /* frame[0] = type byte */
    size_t frame_len;
    size_t len;
    bool in_frame;
    bool escaped;
    bool discard;   /* current frame is broken; drop until next FEND */
    kiss_dec_stats_t stats;
} kiss_decoder_t;

void kiss_decoder_init(kiss_decoder_t *d);
/* Feed bytes. Consumes up to n bytes and stops right after a completed
 * frame; *used tells how many were consumed. Call again with the rest. */
kiss_dec_result_t kiss_decoder_feed(kiss_decoder_t *d, const uint8_t *data, size_t n, size_t *used);

static inline uint8_t kiss_type_port(uint8_t type) { return (uint8_t)(type >> 4); }
static inline uint8_t kiss_type_cmd(uint8_t type) { return (uint8_t)(type & 0x0F); }

/* --- M17 helpers ---------------------------------------------------------- */
uint16_t m17kiss_crc16(const uint8_t *data, size_t len); /* poly 0x5935 init 0xFFFF */
bool m17kiss_lsf_valid(const uint8_t *lsf, size_t len);   /* 30 bytes and CRC checks */
bool m17kiss_lsf_is_stream(const uint8_t lsf[M17KISS_LSF_LEN]);

typedef struct {
    uint8_t lich[5];
    uint8_t lich_cnt;   /* 0..5 */
    uint16_t fn;        /* 15-bit frame number */
    bool eos;
    uint8_t payload[16];
    bool crc_present;   /* 26-byte form */
    bool crc_ok;        /* only meaningful if crc_present */
} m17kiss_stream_frame_t;

/* Packs a 26-byte stream data frame with the KISS-link CRC over bytes 6..23. */
void m17kiss_stream_frame_pack(const m17kiss_stream_frame_t *f, uint8_t out[M17KISS_STREAM_FRAME_LEN]);
/* Parses 24- or 26-byte frames. Returns false on wrong length or lich_cnt > 5
 * or non-zero reserved bits. The CRC result is reported, not enforced. */
bool m17kiss_stream_frame_parse(const uint8_t *data, size_t len, m17kiss_stream_frame_t *f);

/* --- M17Link control extension v1 (SetHardware, port 0) ------------------- */
/* Payload: 'M' '1' '7' 'L' version opcode [seq] args...
 * Responses carry opcode | 0x80. Unknown magic must be ignored by both ends. */
#define M17L_CTL_MAGIC0 'M'
#define M17L_CTL_MAGIC1 '1'
#define M17L_CTL_MAGIC2 '7'
#define M17L_CTL_MAGIC3 'L'
#define M17L_CTL_VERSION 1
#define M17L_CTL_HDR 7     /* magic 4 + version + opcode + seq */
#define M17L_CTL_RESPONSE 0x80

enum {
    M17L_OP_PING = 0x01,        /* echo args */
    M17L_OP_GET_INFO = 0x02,    /* -> protocol/firmware version, capabilities, profile */
    M17L_OP_GET_STATUS = 0x03,  /* -> state, tx_armed, counters */
    M17L_OP_TX_DISARM = 0x04,   /* always honoured, immediately */
    M17L_OP_TX_ARM_REQUEST = 0x05, /* asks the radio; the operator must confirm on the radio */
    M17L_OP_SET_POLARITY = 0x06,/* args: rx_invert, tx_invert */
    M17L_OP_ABORT = 0x07,       /* cancel current TX and flush queues */
    M17L_OP_QR_GET = 0x08,      /* quick replies (M17L_CAP_QUICK_REPLIES): -> version, flags, set_seq, set_status, record */
    M17L_OP_QR_SET = 0x09,      /* args: a m17link.quick_replies v1 record -> status, set_seq (KISS_INTERFACE.md 2.3) */
    M17L_OP_GET_DEVICE = 0x0A,  /* -> the device status record v1 (M17L_CAP_DEVICE_STATUS; GATEWAY_SESSION_V1.md): role, authorization, session, channel, last heard, counters. Read only */
    /* FP3.1 (docs/fp31/s3/ENABLING.md). An image answers each of them only with its capability bit, else UNKNOWN_OPCODE */
    M17L_OP_ROLE_GET = 0x0B,    /* -> the role record v1 (M17L_CAP_ROLE_AUTO). Read only */
    M17L_OP_HOST_ATTACH = 0x0C, /* args: the 16 B attach request -> result, role record (M17L_CAP_ROLE_AUTO). Never a TX permission */
    M17L_OP_HOST_DETACH = 0x0D, /* args: nonce u32 -> role record (M17L_CAP_ROLE_AUTO) */
    M17L_OP_IDENT = 0x0E,       /* -> the unit identity record v1 (M17L_CAP_IDENT). Read only */
    M17L_OP_LINK_REPORT = 0x0F, /* reserved, no format yet (M17L_CAP_LINK_REPORT is never set) */
    M17L_OP_RX_META = 0x40,     /* radio -> host, unsolicited (M17L_CAP_GATEWAY_META): metadata of a forwarded reception */
    M17L_OP_ERROR = 0x7F,       /* response only: args = original opcode, error code */
};

/* GET_INFO request, optional first argument: the host's role (M17L_CAP_GATEWAY_META). Older firmware ignores it */
enum { M17L_ROLE_NONE = 0, M17L_ROLE_GATEWAY = 1 };
/* GET_INFO request, optional second argument (M17L_CAP_RX_EVENT): host feature bits. The answer then ends with one more
 * byte, the features the radio turned on. A GET_INFO without it turns them off. With it, a role of M17L_ROLE_KEEP leaves
 * the declared role as it is */
#define M17L_ROLE_KEEP       0xFFu
#define M17L_HOST_F_RX_EVENT 0x01u
/* RX_META: kind, and flags */
enum { M17L_META_PACKET = 1, M17L_META_STREAM_START = 2, M17L_META_STREAM_END = 3 };
#define M17L_META_CRC_OK      0x01u
#define M17L_META_LOCATION_VD 0x02u
#define M17L_META_RSSI_UNKNOWN 0x7F
/* RX_META with M17L_META_EXT_ID: the identity extension follows the flags byte (KISS_INTERFACE.md 2.4.1). Its fields:
 * ext version, event id u16, packet CRC u16, LSF CRC u16, RSSI basis, age u16 ms, CRC-16 over every argument before it */
#define M17L_META_EXT_ID      0x04u
#define M17L_META_EXT_VERSION 1u
#define M17L_META_EXT_LEN     12u
#define M17L_META_AGE_UNKNOWN 0xFFFFu
enum { M17L_RSSI_UNKNOWN = 0, M17L_RSSI_RAW = 1, M17L_RSSI_ESTIMATED = 2, M17L_RSSI_CALIBRATED = 3 };
/* the same event id on the port 1 frame, after the packet's CRC: tag, event id u16, CRC-16 over LSF CRC, packet CRC,
 * tag and event id */
#define M17L_EVENT_TAG        0xE1u
#define M17L_EVENT_LEN        5u
#define M17L_META_QUALITY_UNKNOWN 0xFF
#define M17L_GW_EXT_VERSION 1

enum {
    M17L_ERR_NONE = 0,
    M17L_ERR_UNKNOWN_OPCODE = 1,
    M17L_ERR_BAD_LENGTH = 2,
    M17L_ERR_NOT_ALLOWED = 3,   /* e.g. TX in an RX-only build profile */
    M17L_ERR_BUSY = 4,
    M17L_ERR_VERSION = 5,
};

/* capability bits returned by GET_INFO */
#define M17L_CAP_RX_STREAM   (1u << 0)
#define M17L_CAP_RX_PACKET   (1u << 1)
#define M17L_CAP_TX_STREAM   (1u << 2)
#define M17L_CAP_TX_PACKET   (1u << 3)
#define M17L_CAP_BERT        (1u << 4)
#define M17L_CAP_VOICE_3200  (1u << 5)
#define M17L_CAP_VOICE_1600  (1u << 6)
#define M17L_CAP_STATUS_EXT  (1u << 8)  /* GET_STATUS/GET_INFO carry the extension (KISS_INTERFACE.md, CR-003..006) */
#define M17L_CAP_QUICK_REPLIES (1u << 9) /* QR_GET / QR_SET: read and replace the radio's quick replies (volatile) */
#define M17L_CAP_GATEWAY_META (1u << 10) /* channel activity, RX_META, host role (KISS_INTERFACE.md 2.4) */
#define M17L_CAP_SESSION_HOLD (1u << 11) /* a quiet host still gets a reception to its end (KISS_INTERFACE.md 2.5) */
#define M17L_CAP_DEVICE_STATUS (1u << 13) /* GET_DEVICE answers the device status record (GATEWAY_SESSION_V1.md 3); read only */
#define M17L_CAP_RX_EVENT    (1u << 14) /* RX_META can name the packet it measured: receive event ids (KISS_INTERFACE.md 2.4.1) */
#define M17L_CAP_RELIABLE    (1u << 12) /* reliable addressed messages: the radio repeats only its own messenger's (KISS_INTERFACE.md 2.6) */
#define M17L_CAP_SIMULATION  (1u << 15)  /* the far end is a simulator, not a radio */
#define M17L_CAP_HDRAW       (1u << 16) /* raw HD frames on KISS port 3 (docs/hd-data/RAW_FRAME_INTERFACE.md): FP3 images only */
#define M17L_CAP_HDRAW_TX    (1u << 17) /* port 3 also takes bursts to send (docs/fp3/HOST_CONTRACT.md) */
#define M17L_CAP_HDVOICE_RX  (1u << 18) /* HD LIVE as IMBE frames on port 3 (docs/fp3/HD_VOICE_SERIAL.md) */
#define M17L_CAP_HDVOICE_TX  (1u << 19)
#define M17L_CAP_IDENT       (1u << 20) /* IDENT answers with an identity (docs/fp31/s3/ENABLING.md 3); clear when none was read */
#define M17L_CAP_ROLE_AUTO   (1u << 21) /* ROLE_GET, HOST_ATTACH, HOST_DETACH: the automatic role (docs/fp31/s3/ENABLING.md 2) */
#define M17L_CAP_LINK_REPORT (1u << 22) /* reserved */
#define M17L_PORT_HDRAW      3u

/* --- FP3.1 automatic role and unit identity (docs/fp31/s3/ENABLING.md) ------ */
#define M17L_ROLEREC_VERSION 1u
#define M17L_ROLEREC_LEN     20u
#define M17L_ATTACH_VERSION  1u
#define M17L_ATTACH_LEN      16u    /* version, host role, callsign 6 B, host capabilities u32, nonce u32 */
#define M17L_IDENT_VERSION   1u
#define M17L_IDENT_LEN       13u    /* version, source, id 8 B, data flash JEDEC id 3 B */
enum { M17L_IDENT_NONE = 0, M17L_IDENT_DATA_FLASH_UID = 1 };
/* what a host promises when it attaches. The first three are required for the automatic Gateway role */
#define M17L_HOSTCAP_RECEIPTS  (1u << 0) /* it answers the receipts of addressed messages itself */
#define M17L_HOSTCAP_STOP      (1u << 1) /* a radio stop or a local PTT ends its transmission and its queue */
#define M17L_HOSTCAP_NO_REPLAY (1u << 2) /* nothing interrupted or uncertain is sent again without a person asking */
#define M17L_HOSTCAP_HDRAW     (1u << 3) /* information only */
#define M17L_HOSTCAP_REQUIRED  7u
/* role policy: the operator's choice. TERMINAL is the PC / Terminal role of FP3 */
enum { M17L_POLICY_AUTO = 0, M17L_POLICY_STANDALONE = 1, M17L_POLICY_GATEWAY = 2, M17L_POLICY_TERMINAL = 3, M17L_POLICY_COUNT };
enum { M17L_ROLESRC_DEFAULT = 0, M17L_ROLESRC_RADIO_KEY = 1, M17L_ROLESRC_STORED = 2, M17L_ROLESRC_AUTO = 3 };
/* evidence: what the radio sees now */
enum { M17L_REV_SESSION = 1, M17L_REV_DECLARED = 2, M17L_REV_ATTACHED = 4, M17L_REV_CALLSIGN = 8, M17L_REV_CAPS = 16, M17L_REV_FRESH = 32,
       M17L_REV_ALL = 63 };
/* why the automatic role is not Gateway: the first thing missing */
enum { M17L_ROLEWHY_NONE = 0, M17L_ROLEWHY_MANUAL = 1, M17L_ROLEWHY_NO_SESSION = 2, M17L_ROLEWHY_NOT_DECLARED = 3, M17L_ROLEWHY_NOT_ATTACHED = 4,
       M17L_ROLEWHY_CALLSIGN = 5, M17L_ROLEWHY_CAPS = 6, M17L_ROLEWHY_STALE = 7, M17L_ROLEWHY_LOCAL_PTT = 8, M17L_ROLEWHY_BUSY = 9 };
enum { M17L_RRF_ATTACHED = 1, M17L_RRF_PTT_HOLD = 2, M17L_RRF_DEFERRED = 4 };   /* role record flags */
enum { M17L_ATTACH_OK = 0, M17L_ATTACH_BAD_VERSION = 1, M17L_ATTACH_BAD_ROLE = 2, M17L_ATTACH_NO_STATION = 3, M17L_ATTACH_CALLSIGN = 4,
       M17L_ATTACH_CAPS = 5, M17L_ATTACH_STALE = 6, M17L_ATTACH_NOT_DECLARED = 7, M17L_ATTACH_LOCAL_PTT = 8, M17L_ATTACH_NEVER = 0xFF };

typedef struct {
    uint8_t version;
    uint8_t opcode;   /* including M17L_CTL_RESPONSE bit */
    uint8_t seq;
    const uint8_t *args;
    size_t args_len;
} m17l_ctl_t;

/* Builds the SetHardware payload (not KISS-encoded). Returns length or 0. */
size_t m17l_ctl_build(uint8_t opcode, uint8_t seq, const uint8_t *args, size_t args_len,
                      uint8_t *out, size_t out_cap);
/* Parses a SetHardware payload. Returns false if it is not ours. */
bool m17l_ctl_parse(const uint8_t *payload, size_t len, m17l_ctl_t *out);

#ifdef __cplusplus
}
#endif
#endif
