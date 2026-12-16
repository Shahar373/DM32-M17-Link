<!-- SPDX-License-Identifier: MIT -->
# Phase 25A: the 25 dynamic states

Each state is a uiSim script on the E.3 build (SIMULATION, SYNTHETIC data). The same script renders English and
Hebrew. Pictures: `docs/development/ui-previews/phase25a/png/e3_<en|he>_dark_<id>.png`. Regenerate with
`tools/home-e3/render_gallery.py`. Nothing here keys a transmitter: `pttdown` is the simulator's PTT.

| # | State | What E.3 shows | Script (uiSim) |
|---|---|---|---|
| 1 | M17 idle (M17 במנוחה) | Gray meter at -101 dBm, last heard 4X1ABC with its average, 1 new message | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 m17lq:full m17apps:report,4X1ABC wait:1000 wait:4500` |
| 2 | M17 receiving (M17 בקליטה) | "Receiving", green bar to -78 dBm; RadioFoundry's call lines below | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 m17lq:full m17apps:report,4X1ABC rssi:-78 m17rx:4X1ABC,ALL,3,voice wait:1500 wait:4500` |
| 3 | M17 transmitting (simulated PTT) (M17 בשידור (PTT מדומה)) | Red TX state, elapsed time, "2:53 left of 3:00"; no RSSI, no power figure | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 m17lq:full m17apps:report,4X1ABC pttdown wait:2000 wait:4500` |
| 4 | M17 voice 3200 (M17 קול 3200) | `V 3200` in the mode row | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 m17lq:full m17apps:report,4X1ABC wait:1000 wait:4500` |
| 5 | M17 1600 voice + data (M17 קול 1600 ונתונים) | `V+D 1600`; stream type "Voice + data" in the call lines | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 m17lq:full m17apps:report,4X1ABC ok 6 0 down down down down down ok wait:3000 long:back wait:600 rssi:-90 m17rx:4X1ABC,ALL,3,voice-data wait:1500 wait:4500` |
| 6 | Incoming Hebrew message (הודעה נכנסת בעברית) | "2 new", From 4X1ABC, Hebrew text right-to-left | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 m17apps:report,4X1ABC m17apps:msg,4X1ABC,הגעתי_לנקודה,_ממתין_ליד_השער wait:1000 wait:4500` |
| 7 | Incoming English message (הודעה נכנסת באנגלית) | English text, ellipsis in the middle when long | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 m17apps:report,4Z5XYZ m17apps:msg,4Z5XYZ,Meeting_at_08:30_at_the_north_gate wait:1000 wait:4500` |
| 8 | Outgoing, awaiting receipt (יוצאת, ממתינה לאישור) | "To 4X1ABC", "awaiting receipt" (gray). Never "delivered". | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 m17lq:full m17apps:report,4X1ABC m17apps:msg,4X1ABC,QRV wait:400 ok 8 down down down down down down down ok ok down ok down ok down down down down ok wait:2000 long:back wait:600 wait:4500` |
| 9 | Outgoing, delivered (יוצאת, נמסרה) | "delivered" (green), only after N0PEER's receipt | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 m17lq:full m17apps:report,N0PEER m17apps:msg,N0PEER,QSL? wait:400 ok 8 down down down down down down down ok ok down ok down ok down down down down ok wait:2000 long:back wait:600 wait:4500` |
| 10 | Outgoing, failed (יוצאת, נכשלה) | "channel busy" (amber), the Sent list's own reason | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 m17lq:full m17apps:report,4X1ABC m17apps:msg,4X1ABC,QRV m17apps:fail,busy wait:400 ok 8 down down down down down down down ok ok down ok down ok down down down down ok wait:2000 long:back wait:600 wait:4500` |
| 11 | Analog FM receiving (FM אנלוגי בקליטה) | `[FM] 25k`, green bar | `dlmode:fm rssi:-84 fmrx wait:1500 wait:4500` |
| 12 | DMR (DMR) | `[DMR] CC1 TS1 TG 3100 USA` | `dlmode:dmr wait:1000 wait:4500` |
| 13 | Aviation AM reception (קליטת תעופה AM) | VFO A 124.500, "RX only", `[AM] Air Band AM SQ5`, green bar | `dlvfo:124500000 airam:on rssi:-93 fmrx wait:1500 wait:4500` |
| 14 | VFO (VFO) | "VFO A" amber, "Step 25k", "Shift Off" | `dlvfo:145500000 wait:1000 wait:4500` |
| 15 | Host connected (data) (מחשב מחובר (נתונים)) | "Host Linked  RX 1250  TX 0" | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 usbnet:on m17host:host wait:1000 wait:4500` |
| 16 | USB disconnected (USB מנותק) | No host line; nothing else changes | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 usbnet:off m17host:off wait:1000 wait:4500` |
| 17 | GPS without a fix (GPS ללא קיבוע) | Hollow GPS icon in the strip, no clock | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 m17lq:full m17apps:report,4X1ABC gps:search wait:1000 wait:4500` |
| 18 | GPS fix (simulated) (קיבוע GPS (מדומה)) | "12:35 UTC" (the simulated fix's time) | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 m17lq:full m17apps:report,4X1ABC gps:fix wait:1000 wait:4500` |
| 19 | Low battery (סוללה חלשה) | 9% amber battery in the strip, RadioFoundry's warning | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 m17lq:full m17apps:report,4X1ABC battery:9 wait:1000` |
| 20 | No valid signal reading (אין קריאת אות תקפה) | "-- dBm", outlined empty bar | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 m17lq:full m17apps:report,4X1ABC rssi:0 wait:1000 wait:4500` |
| 21 | Very long channel name (שם ערוץ ארוך מאוד) | Name as stored (16 characters) | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 chname:Repeater_Haifa_Carmel_North_Link_438.725 wait:1000 wait:4500` |
| 22 | Unknown callsign (אות קריאה לא ידוע) | "Receiving"; call lines without a callsign (stream joined late); last heard unchanged | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 rssi:-96 m17rx:X,X,3,late wait:1500 wait:4500` |
| 23 | Maximum unread (inbox full, 12) (מקסימום לא נקראו (תיבה מלאה, 12)) | "12 new" (the inbox holds 12; the code caps the count at "99+") | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 m17apps:msg,4X1ABC,QRV m17apps:msg,4Z5XYZ,73 m17apps:msg,4X6TT,QSL m17apps:msg,4X1ABC,ok m17apps:msg,4Z1RR,copy m17apps:msg,4X6TT,on_my_way m17apps:msg,4Z5XYZ,check m17apps:msg,4X1ABC,QRX_5 m17apps:msg,4Z1RR,roger m17apps:msg,4X6TT,QTH? m17apps:msg,4Z5XYZ,QSY_438.725 m17apps:msg,4X1ABC,last_one wait:1000 wait:4500` |
| 24 | No recent activity (אין פעילות אחרונה) | "Nobody yet", "No messages yet" | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 wait:1000 wait:4500` |
| 25 | Mixed Hebrew and English (עברית ואנגלית מעורבות) | Hebrew/English name and message, numbers kept left to right | `m17 dlmode:m17 m17tx:3,ALL rssi:-101 chname:ממסר_Carmel_438.725 m17apps:report,4X1ABC m17apps:msg,4X1ABC,QSL_תודה_על_ה-QSO_ב-438.725 wait:1000 wait:4500` |

## Transitions

One script, cut after each step (`png/e3_en_dark_t1..t5`): idle → a stream opens at -95 dBm → the signal rises to
-80 dBm → the stream ends → a message arrives. Only the rows that change are redrawn by the display driver; the
counts are in [PERFORMANCE.md](PERFORMANCE.md).

## Signal levels

`png/e3_en_dark_s1_weak` (-114 dBm, 2 segments), `s2_strong` (-64 dBm, 18 segments), `s3_none` (no reading).

## How the simulator produces the data

| Token | Effect | Source |
|---|---|---|
| `rssi:<dBm>` | the view's RSSI (0 = no reading) | overlay 1100 (new) |
| `rxsleep:on` | battery save has the receiver off | overlay 1100 (new) |
| `airam:on` | the view's air-band AM flag | overlay 1100 (new) |
| `chname:<text>` | the current channel's name | overlay 1100 (new) |
| `m17rx:`, `m17end`, `pttdown`, `dlmode:`, `dlvfo:`, `gps:`, `battery:`, `m17host:`, `usbnet:`, `theme:` | radio view fixtures | existing uiSim |
| `m17apps:msg`, `report`, `fail`; `m17lq:full` | messenger and link-quality fixtures; N0PEER answers receipts, 4X1ABC does not | existing `sim/m17l_apps_sim.c` |
