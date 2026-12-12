// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// DM32-M17-Link host data path inside RadioFoundry: the M17 KISS TNC (firmware/host_interface in DM32-M17-Link) bound
// to the host link, the M17 receiver and the radio core's M17 message transmitter. Built with CONFIG_M17LINK_KISS.
//
//   receiver (m17_rx.c, m17_air.c) --m17link_tap_*()--> bounded record ring --> host link task --> KISS to the host
//   host KISS --> TNC rules (armed, own callsign, no encryption, air time) --> radio_req_m17_packet_send()
//                 --> the radio core's message pipeline: CSMA, the central TX gate (inhibit, band, battery, RX-only
//                     build), TOT and the 2.5 s packet limit
//
// Host TX starts disarmed at every power-up. Arming needs the operator's OK on the radio (m17link_host_confirm), and is
// dropped on any channel, zone, codeplug or callsign change, when the host goes quiet for 30 s, and on request.
#ifndef M17LINK_RF_H
#define M17LINK_RF_H

#include <stdbool.h>
#include <stdint.h>
#include "config.h"

#if CONFIG_M17LINK_KISS

// Receiver taps (the M17 provider's deferred task). Cheap when no host session is open
bool m17link_tap_wanted(void);
void m17link_tap_lsf(const uint8_t lsf[30]);
void m17link_tap_stream(uint8_t lich_cnt, const uint8_t chunk[5], uint16_t fn_raw, const uint8_t payload[16], int errs,
			bool lich_bad);
void m17link_tap_packet(const uint8_t lsf[30], const uint8_t *type_and_data, uint16_t len);
void m17link_tap_end(void);

// Host link: register the TNC (from hostlink_start)
void m17link_host_start(void);

typedef enum { M17LINK_PERSONALITY_M17 = 0, M17LINK_PERSONALITY_APRS = 1 } m17link_personality_t;

typedef struct {
	uint8_t personality;		// m17link_personality_t
	bool session;			// a host spoke M17 KISS in the last 30 s
	bool armed;			// host TX allowed now
	bool confirm_pending;		// the host asked: the radio must show the question
	bool tx_capable;		// the build can transmit packets (not lab-rx-only, M17 packet built)
	uint32_t rx_frames, rx_packets, ring_drops, untrusted_drops, tx_submitted, tx_refused;
	uint32_t tx_streams, tx_stream_frames, tx_stream_aborts, stream_underruns, host_dropped_frames;
} m17link_host_status_t;

// UI task (any task): a snapshot, the operator's answer, disarm, and the TNC choice when APRS is built too
void m17link_host_status(m17link_host_status_t *out);
void m17link_host_confirm(bool allow);
void m17link_host_disarm(void);
bool m17link_host_select(m17link_personality_t p);	// false: not available in this build

// The read-only status as view keys (Debug Link section "m17link", HTTP GET /api/view?section=m17link)
#include "debuglink/dl_fmt.h"
void m17link_view(dl_text_t *t);

#endif
#endif
