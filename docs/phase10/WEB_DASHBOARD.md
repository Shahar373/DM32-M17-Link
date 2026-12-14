<!-- SPDX-License-Identifier: MIT -->
# M17Link Gateway: web dashboard

A single-page dashboard served by the gateway itself at `http://127.0.0.1:8017/`. Plain HTML, CSS and JavaScript
(`gateway/m17link_gateway/web/static/`, about 71 KB, no build step, **no CDN, no external font or script**), so it
works on a Pi with no Internet. Screenshots: [docs/development/ui-previews/phase10/](../development/ui-previews/phase10/).

## Pages (13)

| Page | Shows | Actions (role) |
|---|---|---|
| Overview | gateway, radio, queue, today's counts, host, recent traffic | |
| Conversations | threads per station or Telegram user, Hebrew and English, state of each message with its evidence | send (operator), authorize, cancel, retry |
| Contacts | stations heard: first/last heard, counts, link summary | edit name/notes (operator) |
| Devices | the gateway's radio: firmware, capabilities, armed, inhibit, connection history | request arm (operator) |
| Link Quality | per station: frames, bad frames, LICH errors, corrected bits, RSSI where the radio reports it; SCALED shown when the radio scaled its counters; the source of every number | |
| Transfer Center | files in and out: progress bitmap, fragments, resends, state; pending ACKs | send a file, authorize, cancel, retry (resume); send ACKs |
| Voice | voice messages: codec, bitrate, seconds, size, ratio, air time estimate; play decoded audio | record/upload, synthetic test message (operator) |
| Queue | everything waiting, why, and for whom | authorize all, cancel |
| Radio Health | the radio's own health view (via `view_url`) or the simulated one | |
| Gateway Health | pump, CPU, memory, disk, temperature (`n/a` when the host does not report it), queue depth over time | |
| Telegram | mode (mock or bot), users seen, refused, outage state, recent traffic | |
| Event Log | system, radio, connection and (operator) audit events | |
| Settings | the configuration without secrets; quick reply profiles; backup | profiles and backup (admin) |

In simulation a yellow **SIMULATION** banner is always visible and a simulation panel lets an operator make a
station send, confirm or decline Host TX as the radio's operator, and inject faults (unplug, radio restart, TX
inhibit, Telegram outage).

## Language and layout

- Hebrew and English, switched with one button, remembered per browser. Hebrew turns the whole layout to RTL
  (`dir="rtl"`, logical CSS properties); callsigns, ids and numbers stay LTR inside it.
- Responsive: a phone gets one column and a collapsible menu (tested at 390 x 844).
- Message text is always rendered as text (never as HTML).

## Live updates

The page opens the WebSocket (`/api/v1/ws`), authenticates in the first message, and refreshes the visible page on
events. On `resync` (it fell behind, or reconnected after the ring moved on) it reloads the state over REST. It
reconnects every 2 s, resumes from the last event seq it saw, and shows Live or Reconnecting in the header.

## Login

A token (`m17link-gateway token create NAME ROLE`) typed on the login screen, kept in `sessionStorage` (gone when
the tab closes). The demo opens with `#token=...` in the URL fragment: fragments are never sent to the server, and
the page removes it from the address bar at once.

## Security headers

`Content-Security-Policy: default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self';
connect-src 'self'; media-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'self';
frame-ancestors 'none'` (no inline script, no inline style attribute), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
`Cache-Control: no-store` on the API.
