# FP3.1 Hebrew radio menus (S3, Phase C)

Profiles `m17link-dedicated` and `m17link-engineering` (`CONFIG_M17LINK_NAV4`, overlay `3200-m17link-fp31-nav4.patch`).
`m17link-fp3-full` keeps the nine-row hub and is not touched. **All evidence here is SIMULATION on made-up data. Nothing was seen on
a radio.** Names, positions, levels and callsigns in the pictures are invented.

## The menu

| Entry | What is in it |
|---|---|
| 1 **קשר** | מצב עכשיו, ערוצים, אזורים, אנשי קשר, תחנות שנשמעו, אחרונים, איכות קישור, מצבי M17, הודעות DMR |
| 2 **הודעות** | the messenger, as before |
| 3 **מיקום** | the Location menu, as before |
| 4 **הגדרות** | הגדרות המכשיר, חסימת שידור, תפקיד המכשיר, כלים, אבחון ושחזור |

Every page of FP3 Full that is in the image is still reachable. Diagnostics and recovery: הגדרות > 5.

![Main menu](screens/02_menu.png) ![קשר](screens/03_communication.png) ![הגדרות](screens/09_settings.png) ![אבחון](screens/12_diagnostics.png)

## Where each state is shown

| State | Home | מצב עכשיו (קשר > 1) |
|---|---|---|
| Active channel and destination | yes | yes |
| Effective mode and PTT voice | mode in the strip | yes |
| Local receive quality | dBm row | yes, `~` = the scale is not calibrated on this radio |
| Peer feedback | – | only this radio's own level, from the chosen station's report, when that **reading** is at most 120 s old; else "אין משוב טרי" |
| GPS validity | row | yes |
| Battery | strip | yes |
| Messages | strip (envelope) | new count, or the last sent message's state |
| Gateway | row | yes |
| Transmit inhibit | row, amber, "השידור חסום" | yes, with the reason; also in the main menu |

120 s is a chosen `max_age_s`. SHARED_CONTRACTS C11 names no number.

![Home](screens/01_home.png) ![Home, transmit blocked](screens/10_tx_blocked.png) ![Now](screens/04_now.png) ![Now with feedback](screens/05_now_feedback.png)

## Finding: which Home the radio draws

The DM-32UV hides 10 px at the left and right, so the firmware draws on 220 × 310 (`CONFIG_DISPLAY_INSET_LEFT=10`, `_RIGHT=10` in every
DM32 build). Home design E.3 asks for at least 240 px of width (`E3_MIN_W`, `core/ui/m17l_home_e3.c`) and declines below it. So
**by the code, the installed FP3 Full shows RadioFoundry's Home, not E.3**; the E.3 pictures in earlier documents were drawn at the
simulator's `240x320`, which has no hidden edges. To be confirmed by looking at a radio.

"Preserve the current home screen structure" is therefore read as: the Home the radio draws. It keeps every line in its place, and four
rows were added in the part it leaves empty. E.3 still builds and also got the GPS / Gateway line. Whether E.3 should be made to fit
220 px is the owner's choice; E.3's code is in the image either way.

## What was checked (`tests/fp31_firmware/test_ux.py`)

`ui_crawl.py` walks the menus in the simulator at the radio's geometry (`240x320i10x5`): about 260 distinct screens of 76 kinds.

| Rule | Check |
|---|---|
| HE-1 no English sentence | every text on every screen walked, against an allow-list of acronyms, units and the simulator's own names. Exceptions: the driver page `diag` and the licences on `about` |
| HE-2 every key has Hebrew | the generator refuses a Hebrew-only image with a text that would show English |
| HE-3 length | no text shortened, no text outside the screen or over another, at the radio's geometry |
| HE-5 mixed lines | visual order in C and in the Python reference: `SHAHAR-1: בסדר 73`, `433.475 MHz`, `-105 dBm`, `85%` and others |
| States | inhibit on Home, menu and Now; lost fix; feedback fresh, old, repeated, about another station |

The walk opens lists; it does not type text, run a call, or open every confirmation. Texts reached only that way are covered by HE-2 and
not by the length check.

A number with a Latin unit inside a Hebrew sentence (`תדר 433.475 MHz`) is laid out by the Unicode rules, as on a phone: the unit is to
the left of the number. Alone in a value it reads `433.475 MHz`.

Other panels (not the DM-32UV), walked for information: `240x320` 13 and `220x176` 31 layout remarks, `160x128` 46, nearly all in the
message editor's word bar. They are not fixed.

Changed texts live in `firmware/rf_tree/core/m17link/he_only.po` and apply to Hebrew-only images alone. The eight editable quick replies
start in Hebrew there; a radio that already stored its own keeps them.

![Messages](screens/06_messages.png) ![Mixed message](screens/07_message_mixed.png) ![Location](screens/08_location.png) ![Health](screens/14_health.png)

## Cost (BUILD)

| | before (3100) | with NAV4 | |
|---|---|---|---|
| dedicated flash | 683,288 | 686,184 | +2,896 |
| engineering flash | 708,304 | 711,220 | +2,916 |
| RAM, every stack margin | | | no change |

Pictures: `tools/radio_ui/fp31_gallery.sh TREE docs/fp31/s3/screens`.
