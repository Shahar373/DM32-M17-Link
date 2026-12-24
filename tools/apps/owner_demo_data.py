# SPDX-License-Identifier: MIT
"""SYNTHETIC example configuration for the owner's demonstration (tools/apps/owner_demo.mjs). Invented names,
example frequencies: not a band plan and not anybody's real setup."""
import sys

from m17link import cps
from m17link.domain import model


def document() -> model.Document:
    ch = cps.Channel
    channels = [
        ch("M17 Field", 433_475_000, 433_475_000, "M17", can=1, contact="@ALL"),
        ch("M17 Car Link", 433_550_000, 433_550_000, "M17", can=2, contact="SHAHARG1"),
        ch("RPT North", 438_800_000, 431_200_000, "FM", ctcss_tx=88.5),
        ch("Local FM", 145_500_000, 145_500_000, "FM"),
        ch("DMR Test", 438_612_500, 431_012_500, "DMR", color_code=1, timeslot=2, contact="Test Group"),
        ch("Air Listen", 118_100_000, None, "AM-RX", bandwidth_khz=25),
    ]
    doc = model.Document(cps.Codeplug(
        callsign="SHAHAR-1", channels=channels,
        zones=[{"name": "Field", "channels": ["M17 Field", "M17 Car Link", "Local FM"]},
               {"name": "Home", "channels": ["RPT North", "DMR Test", "Air Listen"]}],
        contacts=[{"name": "SHAHARG1", "kind": "M17", "address": "SHAHARG1"},
                  {"name": "@ALL", "kind": "M17", "address": "@ALL"}],
        talkgroups=[{"name": "Test Group", "id": 9990, "timeslot": 2}]))
    doc.channel_ext = {"M17 Field": {"alias": "שטח", "power_level": "4", "note": "ערוץ ראשי (הדגמה)"},
                       "M17 Car Link": {"alias": "קשר לרכב", "power_level": "2"},
                       "RPT North": {"alias": "ממסר צפון", "power_level": "5"}}
    return doc


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(model.make_backup(document(), note="owner demo, SYNTHETIC"))
