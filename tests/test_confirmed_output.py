"""What the teacher changed and confirmed is what gets handed out (#26): the Word sheet and the spreadsheet are read back
in; the replaced text, points and grade of the proposal stand nowhere. Test data only."""
import docx
import openpyxl

from penpal import classreport, export, library, scales
from penpal.app import Api

TPL = {"blocks": [{"id": "b", "kind": "parts", "parts": [{"id": "A1", "title": "Aufgabe 1", "max": 20}]}]}


def _assessed():
    c = library.create_class("10a", "history", "10", "de-np15-he", ["Test Person"])
    a = library.create_assignment(c["id"], "KA", "", TPL)
    sid = c["students"][0]["id"]
    with library.editing(a["id"]) as aa:
        library.submission(aa, sid).update(assessment={
            "parts": {"A1": {"points": 7, "ai_points": 7, "comment": "Vorschlagstext zur Aufgabe", "positives": [], "negatives": []}},
            "feedback": {"overall": "Vorschlagstext insgesamt"}})
    return c, a["id"], sid


def _sheet(tmp_path, c, aid, sid):
    a = library.get_assignment(aid)
    f = export.feedback_doc(tmp_path / "s.docx", c, a, c["students"][0], a["submissions"][sid], scales.for_class(c), "de")
    d = docx.Document(str(f))
    return "\n".join([p.text for p in d.paragraphs] + [x.text for t in d.tables for r in t.rows for x in r.cells])


def _report(tmp_path, c, aid):
    f = classreport.overview_doc(tmp_path / "k.docx", c, library.get_assignment(aid), scales.for_class(c), "de")
    d = docx.Document(str(f))
    return "\n".join([p.text for p in d.paragraphs] + [x.text for t in d.tables for r in t.rows for x in r.cells])


def _row(tmp_path, c, aid):
    f = export.overview_xlsx(tmp_path / "o.xlsx", c, library.get_assignment(aid), scales.for_class(c), "de")
    ws = openpyxl.load_workbook(f).worksheets[0]
    return {h.value: v.value for h, v in zip(ws[2], ws[3])}


def test_the_sheet_holds_the_teachers_text_points_and_grade_not_the_proposal(sandbox, tmp_path):
    c, aid, sid = _assessed()
    body = _sheet(tmp_path, c, aid, sid)
    assert "03 NP" in body                                           # 7 of 20 = 35 %: the proposal's grade
    assert "noch nicht bestätigt" in body and _row(tmp_path, c, aid)["bestätigt"] == "nein"
    Api().update_assessment(aid, sid, {
        "parts": {"A1": {"points": 17, "comment": "Mein eigener Kommentar"}},
        "feedback": {"overall": "Mein eigenes Gesamturteil"}, "confirmed": True})
    body = _sheet(tmp_path, c, aid, sid)
    assert "Mein eigener Kommentar" in body and "Mein eigenes Gesamturteil" in body
    assert "17 / 20" in body and "13 NP" in body                     # 85 % in the Hesse key
    assert "Vorschlagstext" not in body and "03 NP" not in body and "7 / 20" not in body.replace("17 / 20", "")
    assert "noch nicht bestätigt" not in body
    row = _row(tmp_path, c, aid)
    assert row["bestätigt"] == "ja" and str(row["Endnote"]).startswith("13")
    report = _report(tmp_path, c, aid)
    assert "1 bestätigt" in report or "davon bestätigt 1" in report.replace("\n", " ")
    assert "13" in report and "03" not in report.replace("2003", "")
