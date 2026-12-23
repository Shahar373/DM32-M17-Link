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
	// Session 2, cycle 2: host data transfers (DATA ONLY and other host streams) for the UI. A transfer is the host's
	// (KISS port 2); the radio has no data mode of its own. Fields after this line were added at the end: older
	// readers are unaffected
	bool tx_inhibit;		// the radio refuses every TX now: settings TX inhibit, RX-only channel or build
	bool stream_capable;		// this build can send host streams (KISS TX path, not RX-only)
	bool stream_active;		// the TNC is taking a stream's frames from the host now
	bool stream_on_air;		// the radio still holds a host stream: open, queued or on air (also after EOS)
	bool stream_draining;		// after the EOS frame: the radio airs what it queued
	bool cancel_pending;		// m17link_host_cancel() asked, not yet applied (next host link poll, <= 20 ms)
	uint8_t stream_queued;		// frames waiting in the radio's host queue
	uint8_t stream_capacity;	// its size; 0 when the build has no host stream TX
	uint8_t last_result;		// M17_TNC_RESULT_* (KISS_INTERFACE.md 2.1), 0 none since power-up
	uint8_t last_refusal;		// M17_TNC_REFUSE_*, 0 none
	uint8_t result_seq;		// moves with every new result or refusal (wraps)
	uint32_t tx_completed;		// host streams aired to their EOS frame since power-up
	uint32_t zero_fill;		// stream frames the radio sent as zeros because the host was late
} m17link_host_status_t;

// UI task (any task): a snapshot, the operator's answer, disarm, and the TNC choice when APRS is built too
void m17link_host_status(m17link_host_status_t *out);
// A host session is open and the host declared the gateway role (KISS GET_INFO argument). Any task
bool m17link_host_gateway(void);
void m17link_host_confirm(bool allow);
void m17link_host_disarm(void);
// The operator cancels a host transfer on the radio: the stream stops, or its drain after the EOS frame; the result
// reads ABORTED and host TX stays armed. Applied by the host link task within one poll (cancel_pending until then)
void m17link_host_cancel(void);
// The radio refuses every TX now: settings TX inhibit, RX-only build, or channel_rx_only (radio_view_t.ch.rx_only from
// the caller's own view copy; the UI task has one). Any task
bool m17link_tx_inhibited(bool channel_rx_only);
// The TX inhibit setting itself, and a request to change it (FP2, F-12; saved as every radio setting is). false: not
// done, switching it off needs the radio's own keys
bool m17link_inhibit_set(void);
bool m17link_inhibit(bool on);
bool m17link_host_select(m17link_personality_t p);	// false: not available in this build

// The read-only status as view keys (Debug Link section "m17link", HTTP GET /api/view?section=m17link)
#include "debuglink/dl_fmt.h"
void m17link_view(dl_text_t *t);

#endif
#if CONFIG_M17LINK_HD_TX
uint32_t m17link_host_aborts(void);	// counts Abort, disarm and session ends. Any task
bool m17link_hd_host_answers(void);	// a computer answers HD DATA in the radio's place (UI task)
bool m17link_host_tx_holds(uint64_t serial, uint32_t since_ms, uint32_t now_ms);	// a computer's request that has to wait on (radio task)
#endif
#endif
