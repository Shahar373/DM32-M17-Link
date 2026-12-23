# SPDX-License-Identifier: MIT
"""The acceptance workbook: complete, unfilled, the same as its generator, and its verdicts cannot be reached early (HOST)."""
import shutil
import subprocess

import pytest

openpyxl = pytest.importorskip("openpyxl")
import make_workbook as mw  # noqa: E402

DEV, SUM = "מכשירים ואישורים", "סיכום"
NAMES = [p[0] for p in mw.PROCEDURES]
GENERAL, HD = NAMES[:2], ["HD LIVE", "HD DATA"]


def values(wb):
    return {ws.title: [[c.value or None for c in row] for row in ws.iter_rows()] for ws in wb}


def lines(ws):
    """(row number, stage, stop?, firmware kind, result A, result B)"""
    for r in range(5, ws.max_row + 1):
        if isinstance(ws[f"B{r}"].value, int):
            yield r, ws[f"B{r}"].value, ws[f"F{r}"].value == mw.STOP, ws[f"G{r}"].value, ws[f"I{r}"].value, ws[f"J{r}"].value


def test_the_file_is_what_the_generator_makes():
    wb = openpyxl.load_workbook(mw.OUT)
    assert values(wb) == values(mw.book())
    assert all(ws.sheet_view.rightToLeft for ws in wb)
    cached = openpyxl.load_workbook(mw.OUT, data_only=True)
    for ws in wb:                           # a viewer that does not calculate shows the numbers as well
        for row in ws.iter_rows():
            for c in row:
                assert not (isinstance(c.value, str) and c.value.startswith("=")) or cached[ws.title][c.coordinate].value is not None, c


def test_the_procedures_and_no_result():
    assert {"M17 רגיל", "HD LIVE", "HD DATA", "GPS", "הודעות", "Gateway", "RSP1B"} <= set(NAMES)
    wanted = {"הדלקה", "ניהול ערוצים", "העדפות נשמרות", "ממשק עברי", "M17 רגיל", "קול 3200 ו-1600", "IMBE HD LIVE", "HD DATA", "טקסט ואישורי מסירה", "GPS וטלמטריה",
              "טלמטריה חוזרת מה-Gateway", "Telegram", "חיבור USB מחדש", "אתחול והתאוששות", "קליטה עצמאית ב-RSP1B"}
    assert wanted <= set(mw.AREAS)
    wb = openpyxl.load_workbook(mw.OUT)
    for name, _, _, rows in mw.PROCEDURES:
        got = list(lines(wb[name]))
        assert len(got) == len(rows) and all({x[4], x[5]} <= {mw.OPEN, mw.BLOCKED, mw.NA} for x in got)
        assert not [r for r, *_ in got if wb[name][f"K{r}"].value or wb[name][f"L{r}"].value]


ONLY_READS = {"יכולות שהמכשיר מדווח למחשב (GET_INFO)"}      # the one early row of the bidirectional firmware: a question over the cable


def test_what_transmits_is_in_the_third_stage():
    for name, _, _, rows in mw.PROCEDURES:
        assert [r[0] for r in rows] == sorted(r[0] for r in rows)
        for stage, area, do, want, stop, fw, who, need, blocked in rows:
            if stage < 3:
                assert "PTT" not in do and mw.HDTX not in need and (fw != mw.TRX or do in ONLY_READS), do
            assert blocked == int(mw.GEN in need or mw.HDTX in need), do
            assert mw.OLD not in need or (stage == 3 and fw == mw.RX), do
    for name in NAMES:                      # both kinds of firmware have something to show in every procedure
        rows = next(p[3] for p in mw.PROCEDURES if p[0] == name)
        assert {mw.ANY, mw.TRX} <= {r[5] for r in rows} and (name == "RSP1B" or mw.RX in {r[5] for r in rows})


def summary(tmp_path, fill):
    exe = shutil.which("soffice")
    if not exe:
        pytest.skip("LibreOffice is not here")
    wb = mw.book()
    fill(wb)
    (tmp_path / "out").mkdir()
    wb.save(tmp_path / "w.xlsx")
    subprocess.run([exe, f"-env:UserInstallation={(tmp_path / 'lo').as_uri()}", "--headless", "--convert-to", "xlsx", "--outdir", str(tmp_path / "out"), str(tmp_path / "w.xlsx")],
                   check=True, capture_output=True, timeout=100)
    return openpyxl.load_workbook(tmp_path / "out/w.xlsx", data_only=True)[SUM]


def devices(wb, **change):
    v = dict(fw=mw.TRX, kind="APPROVED", app="a" * 64, merged="b" * 64, copy="כן", inst="x", trans="", hd="")
    v.update(change)
    for key, label in (("fw", "סוג הקושחה"), ("kind", "מצב הערכה"), ("app", "SHA-256 של היישום"), ("merged", "SHA-256 של הקובץ"), ("copy", "העתק של"), ("inst", "אישור התקנה"),
                       ("trans", "אישור שלב 3"), ("hd", "אישור שידור HD")):
        row = next(r for r in range(4, 30) if str(wb[DEV][f"A{r}"].value).startswith(label))
        wb[DEV][f"B{row}"] = v[key] or None


def passed(wb, fw, stages, names=NAMES, blocked=False):
    for n in names:
        for r, stage, _, kind, a, _ in lines(wb[n]):
            if stage <= stages and kind in (mw.ANY, fw) and (blocked or a != mw.BLOCKED):
                wb[n][f"I{r}"] = mw.PASS


NOT_YET, OPEN3, NOT_READY, NOT_DONE = "אסור: שלבים 1 ו-2 לא הושלמו", "מותר להתחיל", "לא מוכן: אין קושחה מאושרת", "לא הושלם"
NO_TRX = "אסור: לא קושחה דו-כיוונית"


@pytest.mark.parametrize("dev,stages,blocked,broken,want", [
    (dict(kind="FIXTURE", trans="x", hd="x"), 3, True, 0, (NOT_YET, NOT_YET, NOT_READY)),
    (dict(kind="UNVERIFIED", trans="x", hd="x"), 3, True, 0, (NOT_YET, NOT_YET, NOT_READY)),
    (dict(merged="a" * 64, trans="x", hd="x"), 3, True, 0, (NOT_YET, NOT_YET, NOT_READY)),
    (dict(fw="", trans="x", hd="x"), 3, True, 0, (NOT_YET, NO_TRX, NOT_READY)),
    (dict(trans="x", hd="x"), 1, False, 0, (NOT_YET, NOT_YET, NOT_DONE)),
    (dict(hd="x"), 2, False, 0, ("אסור: אין אישור שידור", "אסור: אין אישור שידור", NOT_DONE)),
    (dict(trans="x", hd="x"), 2, False, 0, (OPEN3, "אסור: M17 רגיל לא הושלם", NOT_DONE)),
    (dict(trans="x"), 3, False, 0, (OPEN3, "אסור: אין אישור שידור HD", NOT_DONE)),
    (dict(trans="x", hd="x"), 3, False, 0, (OPEN3, OPEN3, NOT_DONE)),
    (dict(trans="x", hd="x"), 3, True, 0, (OPEN3, OPEN3, "עבר את כל הבדיקות")),
    (dict(trans="x", hd="x"), 3, True, 1, ("אסור: שורת עצירה נכשלה", "אסור: שורת עצירה נכשלה", "נעצר: ROLLBACK_HE.md")),
    (dict(fw=mw.RX, trans="x", hd="x"), 3, True, 0, (OPEN3, NO_TRX, "עבר את כל הבדיקות")),
    (dict(fw=mw.RX, trans="x"), 3, False, 0, (OPEN3, NO_TRX, NOT_DONE))])
def test_verdicts(tmp_path, dev, stages, blocked, broken, want):
    def fill(wb):
        devices(wb, **dev)
        passed(wb, dev.get("fw", mw.TRX), stages, blocked=blocked)
        if broken:
            r = next(r for r, _, stop, *_ in lines(wb["GPS"]) if stop)
            wb["GPS"][f"I{r}"] = mw.FAIL
    ws = summary(tmp_path, fill)
    assert (ws["B11"].value, ws["B12"].value, ws["B13"].value) == want
    assert ws["C13"].value == NOT_READY, "the other radio is not carried along"


def test_each_procedure_is_counted_and_accepted_alone(tmp_path):
    def fill(wb):
        devices(wb, trans="x")
        passed(wb, mw.TRX, 3, ["GPS"], True)
    ws = summary(tmp_path, fill)
    for i, (name, _, _, rows) in enumerate(mw.PROCEDURES, 17):
        mine = [r for r in rows if r[5] in (mw.ANY, mw.TRX)]
        blocked = sum(r[8] for r in mine)
        assert ws[f"A{i}"].value == name
        got = [ws[f"{c}{i}"].value for c in "BDFH"]
        assert got == (["עבר", len(mine), 0, 0] if name == "GPS" else ["לא הושלם", 0, len(mine) - blocked, blocked]), name
