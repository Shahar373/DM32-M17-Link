# SPDX-License-Identifier: MIT
"""Phase 11 regression: the Hebrew rows of Messages > Sharing and receipts fit the DM-32UV's list row.

In the right-to-left list the label and its value share the 240 px row less the value column the list keeps. Measured
in uiSim (docs/development/ui-previews/phase11/review/he_msg_settings.png): label + space + value fits at 23 columns
and is cut at 27. The Phase 10 labels "הודעות חדשות יוצאות" (with "עם ה-PTT הבא שלי") and "אותיות סופיות אוטומטית"
(with "פועל") were cut, as the Phase 11 visual package showed; overlay 0307 shortened them to "שליחה" and
"סופיות אוטומטית". The strings come from tools/radio_ui/he_translations.py, the table he.po is filled from."""
import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("he_translations", ROOT / "tools" / "radio_ui" / "he_translations.py")
he = importlib.util.module_from_spec(spec)
spec.loader.exec_module(he)

COLUMNS = 24
ON_OFF = ("M17L_VALUE_ON", "M17L_VALUE_OFF")
# label -> the values the row can show (m17link_ui.c set_item)
ROWS = {
    "M17A_SET_LOC": ON_OFF,
    "M17A_SET_BAT": ON_OFF,
    "M17A_SET_RECEIPTS": ON_OFF,
    "M17A_SET_ASK": ON_OFF,
    "M17A_SET_ROUTE": ("M17A_ROUTE_VOICE", "M17A_ROUTE_PACKET"),
    "M17A_SET_KEYPAD": ("M17A_SET_KEYPAD_A", "M17A_SET_KEYPAD_B"),
    "M17A_SET_FINALS": ON_OFF,
    "M17A_SET_NOTICES": ("M17A_SET_NOTICES_LIST", "M17A_SET_NOTICES_POP"),
}


def test_messages_settings_rows_fit_in_hebrew():
    for label, values in ROWS.items():
        for v in values:
            n = len(he.HE[label]) + 1 + len(he.HE[v])
            assert n <= COLUMNS, f"{label} + {v}: {he.HE[label]!r} {he.HE[v]!r} is {n} columns"


def test_the_two_shortened_labels():
    assert he.HE["M17A_SET_ROUTE"] == "שליחה"
    assert he.HE["M17A_SET_FINALS"] == "סופיות אוטומטית"
