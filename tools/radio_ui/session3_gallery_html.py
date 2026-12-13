# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Writes index.html for the Session 3 gallery (tools/radio_ui/session3_gallery.sh).

Usage: session3_gallery_html.py OUT_DIR
"""
import html
import os
import sys

PAIRS = [
    ("Hub", "hub", "Hub row 8 opens M17 messages. Row 2 reads \"DMR messages\" beside it."),
    ("Tools", "tools", "Hotspot, USB network and Single-freq repeater are gone from a build without them (they were dead ends)."),
    ("M17 apps & link", "m17", "Renamed from \"M17 host link\". The codec row is now \"M17 mode: Voice 3200\"."),
    ("M17 messages", "msgs", "Two presses from Home (OK 8). It was four (OK 6 0 OK)."),
    ("Write a message", "write", "The route row is \"Deliver\". Before, the screen had two rows named \"Send\"."),
    ("Quick replies", "quick", "Ten Hebrew replies come first (overlay 0200)."),
    ("Inbox with Hebrew", "inbox", "Before: Hebrew letters show as '?'. After: right to left, per UAX #9."),
    ("Reading a message", "read", "RTL paragraphs are right-aligned and wrap at spaces."),
    ("Home, M17 channel", "home_m17", "Before: RadioFoundry's home. After: layout C (balanced)."),
    ("Home, FM channel", "home_fm", "The same layouts on an FM channel."),
    ("Start-up screen", "splash", "The M17LINK name and a placeholder logo (overlay 0203). The owner's boot lines stay, "
     "and the footer still credits RadioFoundry."),
]
HOMES = [("A minimal", "homeA"), ("B technical", "homeB"), ("C balanced (recommended)", "after"),
         ("RadioFoundry's own", "homeRF")]


def img(name, alt):
    return f'<figure><img src="{name}.png" alt="{html.escape(alt)}"><figcaption>{html.escape(alt)}</figcaption></figure>'


def main(out):
    parts = ["<!DOCTYPE html>", "<!-- SPDX-License-Identifier: MIT -->", '<html lang="en"><head><meta charset="utf-8">',
             "<title>DM32-M17-Link radio UI, Session 3</title><style>",
             "body{font-family:system-ui,sans-serif;background:#111;color:#ddd;margin:24px}",
             "h1,h2{font-weight:600}section{display:flex;flex-wrap:wrap;gap:16px;align-items:flex-start}",
             "figure{margin:0}img{width:240px;image-rendering:pixelated;border:1px solid #444}",
             "figcaption{font-size:13px;max-width:240px}p.note{max-width:760px;color:#aaa}",
             "</style></head><body>", "<h1>DM32-M17-Link radio UI, Session 3</h1>",
             '<p class="note">Every image was rendered by the radio\'s own UI code in the host simulator (240x320, '
             'DM32 daily feature set, tools/radio_ui/session3_gallery.sh). "Before" is the same build with overlays '
             '0200-0202 switched off. Simulated data: a GPS fix, three stations, three messages.</p>']
    parts.append("<h2>Before and after</h2>")
    for title, key, note in PAIRS:
        if not os.path.exists(os.path.join(out, f"after_{key}.png")):
            continue
        parts.append(f"<h3>{html.escape(title)}</h3><p class=\"note\">{html.escape(note)}</p><section>")
        parts.append(img(f"before_{key}", "Before"))
        parts.append(img(f"after_{key}", "After"))
        parts.append("</section>")
    parts.append("<h2>Home screen designs (UI-3)</h2><section>")
    for title, key in HOMES:
        parts.append(img(f"home_{key}_m17", f"{title}, M17"))
    parts.append("</section><section>")
    for title, key in HOMES:
        parts.append(img(f"home_{key}_fm", f"{title}, FM"))
    parts.append("</section>")
    rel = "../../../ui-ux/screens/hebrew"	# Session 1's prototype screens (hebrew_proto.py)
    proto = os.path.join(out, rel)
    if os.path.isdir(proto):
        parts.append("<h2>Session 1's Pillow prototype, for comparison with the inbox and read screens above</h2><section>")
        for f in sorted(os.listdir(proto)):
            if f.endswith(".png"):
                parts.append(f'<figure><img src="{rel}/{f}" alt="{html.escape(f)}"><figcaption>'
                             f"prototype: {html.escape(f)}</figcaption></figure>")
        parts.append("</section>")
    parts.append("</body></html>")
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(parts) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
