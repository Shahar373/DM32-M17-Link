# SPDX-License-Identifier: MIT
"""The acceptance workbook: complete, unfilled, the same as its generator, and its verdicts cannot be reached early (HOST)."""
import pathlib
import shutil
import subprocess

import pytest

openpyxl = pytest.importorskip("openpyxl")
import make_workbook as mw  # noqa: E402

DEV, SUM = "מכשירים ואישורים", "סיכום"
SHEETS = [s[1] for s in mw.STAGES]


def values(wb):
    return {ws.title: [[c.value or None for c in row] for row in ws.iter_rows()] for ws in wb}


def test_the_file_is_what_the_generator_makes():
    wb = openpyxl.load_workbook(mw.OUT)
    assert values(wb) == values(mw.book())
    assert all(ws.sheet_view.rightToLeft for ws in wb)
    cached = openpyxl.load_workbook(mw.OUT, data_only=True)
    for ws in wb:                           # a viewer that does not calculate shows the numbers as well
        for row in ws.iter_rows():
            for c in row:
                assert not (isinstance(c.value, str) and c.value.startswith("=")) or cached[ws.title][c.coordinate].value is not None, c


def test_every_area_and_no_result():
    wb = openpyxl.load_workbook(mw.OUT)
    seen = set()
    for t in SHEETS:
        for r in wb[t].iter_rows(min_row=5, values_only=True):
            seen.add(r[1])
            assert {r[6], r[7]} <= {mw.OPEN, mw.BLOCKED, mw.NA} and r[8] is None and r[9] is None, r
    assert seen == set(mw.AREAS) and len(seen) == 16
    # whatever needs a radio to send is in the third stage, or blocked until a cabled generator exists
    for r in mw.RX:
        assert "PTT" not in r[1] and ((r[5] == mw.GEN) == bool(r[6]))
    assert all(x[6] for x in mw.TXS if x[0] in (mw.HL, mw.HD))


def verdicts(tmp_path, fill):
    exe = shutil.which("soffice")
    if not exe:
        pytest.skip("LibreOffice is not here")
    wb = mw.book()
    fill(wb)
    (tmp_path / "out").mkdir()
    wb.save(tmp_path / "w.xlsx")
    subprocess.run([exe, f"-env:UserInstallation={(tmp_path / 'lo').as_uri()}", "--headless", "--convert-to", "xlsx", "--outdir", str(tmp_path / "out"), str(tmp_path / "w.xlsx")],
                   check=True, capture_output=True, timeout=100)
    ws = openpyxl.load_workbook(tmp_path / "out/w.xlsx", data_only=True)[SUM]
    return ws["B10"].value, ws["B11"].value


def devices(wb, **change):
    v = dict(kind="APPROVED", app="a" * 64, merged="b" * 64, copy="כן", inst="x", trans="")
    v.update(change)
    for key, label in (("kind", "סוג הערכה"), ("app", "SHA-256 של היישום"), ("merged", "SHA-256 של הקובץ"), ("copy", "העתק של"), ("inst", "אישור התקנה"), ("trans", "אישור שידור")):
        row = next(r for r in range(4, 30) if str(wb[DEV][f"A{r}"].value).startswith(label))
        wb[DEV][f"B{row}"] = v[key] or None


def results(wb, stages, keep=(mw.BLOCKED,)):
    for t in stages:
        for r in range(5, wb[t].max_row + 1):
            if wb[t][f"G{r}"].value not in keep:
                wb[t][f"G{r}"] = mw.PASS


@pytest.mark.parametrize("dev,stages,keep,broken,want", [
    (dict(kind="FIXTURE", trans="x"), 3, (), 0, ("אסור: שלבים 1 ו-2 לא הושלמו", "לא מוכן: אין קושחה מאושרת")),
    (dict(kind="UNVERIFIED", trans="x"), 3, (), 0, ("אסור: שלבים 1 ו-2 לא הושלמו", "לא מוכן: אין קושחה מאושרת")),
    (dict(merged="a" * 64, trans="x"), 3, (), 0, ("אסור: שלבים 1 ו-2 לא הושלמו", "לא מוכן: אין קושחה מאושרת")),
    (dict(trans="x"), 1, (mw.BLOCKED,), 0, ("אסור: שלבים 1 ו-2 לא הושלמו", "לא הושלם")),
    (dict(), 2, (mw.BLOCKED,), 0, ("אסור: אין אישור שידור", "לא הושלם")),
    (dict(trans="x"), 2, (mw.BLOCKED,), 0, ("מותר להתחיל", "לא הושלם")),
    (dict(trans="x"), 2, (mw.BLOCKED,), 1, ("אסור: שורת עצירה נכשלה", "נעצר: ROLLBACK_HE.md")),
    (dict(trans="x"), 3, (mw.BLOCKED,), 0, ("מותר להתחיל", "לא הושלם")),
    (dict(trans="x"), 3, (), 0, ("מותר להתחיל", "עבר את כל הבדיקות"))])
def test_verdicts(tmp_path, dev, stages, keep, broken, want):
    def fill(wb):
        devices(wb, **dev)
        results(wb, SHEETS[:stages], keep)
        if broken:
            assert wb[SHEETS[0]]["E5"].value == mw.STOP
            wb[SHEETS[0]]["G5"] = mw.FAIL
    assert verdicts(tmp_path, fill) == want


def test_no_workbook_step_names_a_forbidden_option():
    text = pathlib.Path(mw.__file__).read_text(encoding="utf-8")
    assert not [x for x in ("--force", "--write-q128", "--replace-stage") if x in text]
