# SPDX-License-Identifier: MIT
"""What the radio said to a stop request, in words, English and Hebrew: for the log and Telegram. The web page translates the codes itself.
"Confirmed" is said only for a record whose state is ``confirmed``."""
from __future__ import annotations

import time

WHY = {"no_answer": ("it did not answer", "הוא לא ענה"), "radio_refused": ("it refused the request", "הוא סירב לבקשה"),
       "still_armed": ("it still says that it is armed", "הוא עדיין מדווח שהוא דרוך"),
       "not_connected": ("there is no connection to it", "אין חיבור אליו"),
       "receiving": ("it is receiving; it is told when the reception ends", "הוא באמצע קליטה; הוא יקבל את הבקשה בסיומה")}


def stop_words(r: dict | None) -> tuple[str, str]:
    """("", "") for a radio that keeps nothing of its own (SDR, simulator)."""
    if not r:
        return "", ""
    cancel = r["kind"] == "abort"
    if r["state"] == "confirmed":
        en, he = ("The radio confirmed the cancellation.", "הרדיו אישר את הביטול.") if cancel else ("The radio confirmed that it is disarmed.", "הרדיו אישר שהוא לא דרוך.")
        if r["packet"] == "may_still_go" and (r["packet_until"] or 0) > time.time():
            en += " Its firmware cannot take back a message that it already has: it may still be transmitted within some seconds. TX inhibit on the radio itself stops it."
            he += " הקושחה שלו לא יכולה לקחת בחזרה הודעה שכבר נמסרה לו: ייתכן שהיא עוד תשודר בשניות הקרובות. חסימת TX ברדיו עצמו עוצרת אותה."
        elif r["packet"] == "taken_back":
            en += " It took back the message it still had."
            he += " הוא לקח בחזרה את ההודעה שעוד הייתה אצלו."
        if r["link_lost"]:
            en += " It could be told only after the connection came back; until then it may have transmitted."
            he += " אפשר היה להודיע לו רק אחרי שהחיבור חזר; עד אז ייתכן ששידר."
        return en, he
    en, he = WHY.get(r["why"], ("it has not answered yet", "הוא עוד לא ענה"))
    return (f"NOT confirmed by the radio: {en}. It may still transmit what it already has. The Gateway keeps trying; to be sure, use TX inhibit on the radio or switch it off.",
            f"הרדיו לא אישר: {he}. ייתכן שישדר את מה שכבר אצלו. השער ממשיך לנסות; כדי להיות בטוחים, חסמו TX ברדיו עצמו או כבו אותו.")
