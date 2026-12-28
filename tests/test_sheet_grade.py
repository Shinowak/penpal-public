"""Feedback sheet and spreadsheet show the shown grade from the one place the window uses too (ADR 0015, #72):
the long form on the sheet, the short form in the spreadsheet; a withheld grade appears nowhere – no grade line,
no marked step, no task or criterion grade – only the points."""
import docx
import pytest

from penpal import export, grading, scales

TPL = {"blocks": [{"id": "b", "kind": "parts", "parts": [
    {"id": "A1", "title": "Aufgabe 1", "max": 10, "criteria": ["1"]},
    {"id": "A2", "title": "Aufgabe 2", "max": 10, "criteria": ["1"]}]}],
    "criteria": [{"id": "1", "code": {"en": "AO1"}, "name": {"en": "Knowledge"}}]}
FULL = {"parts": {"A1": {"points": 8}, "A2": {"points": 7}}}


def work(scale_id, sub, suggest=True):
    cls = {"name": "S5", "subject": "history", "year": "S5", "scale_id": scale_id,
           "students": [{"id": "s1", "name": "Johanna Klein"}]}
    a = {"title": "Test", "template": TPL, "grade_suggestion": suggest, "submissions": {"s1": sub}}
    return cls, a, scales.get(scale_id, None)


def sheet(tmp_path, scale_id, sub, suggest=True, lang="de"):
    cls, a, scale = work(scale_id, sub, suggest)
    out = export.feedback_doc(tmp_path / "b.docx", cls, a, cls["students"][0], sub, scale, lang)
    d = docx.Document(str(out))
    return "\n".join([p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells])


def test_a_confirmed_sheet_shows_the_windows_grade_in_the_long_form(tmp_path):
    sub = {"assessment": FULL, "confirmed": True}
    cls, a, scale = work("es-s4-6", sub)
    long = grading.shown_grade(sub, grading.compute(TPL, FULL, scale), scale, True, "de")["long"]
    assert long == "7,5 – Gut"  # comma in German (#78)
    assert long in sheet(tmp_path, "es-s4-6", sub)


def test_with_the_suggestion_off_an_unconfirmed_sheet_has_the_points_but_no_grade(tmp_path):
    body = sheet(tmp_path, "es-s4-6", {"assessment": FULL}, suggest=False)
    assert "15 / 20 BE" in body and "8 / 10 BE" in body
    for grade in ("7,5", "7.5", "· C", "Gut", "→"):  # no grade line, no task grade, no criterion grade
        assert grade not in body, grade


def test_the_teachers_own_grade_is_on_the_sheet_even_unconfirmed_with_the_suggestion_off(tmp_path):
    body = sheet(tmp_path, "de-np15-he", {"assessment": FULL, "final_override": "13"}, suggest=False)
    assert "13 NP" in body


def table(tmp_path, scale_id, sub, suggest=True):
    import openpyxl
    cls, a, scale = work(scale_id, sub, suggest)
    ws = openpyxl.load_workbook(export.overview_xlsx(tmp_path / "t.xlsx", cls, a, scale, "de")).worksheets[0]
    head = [c.value for c in ws[2]]
    return {h: c.value for h, c in zip(head, ws[3])}


@pytest.mark.parametrize("sub, suggest, final, crit", [
    ({"assessment": FULL, "confirmed": True}, False, "7,5", "7,5"),
    ({"assessment": {"parts": {"A1": {"points": 8}}}}, True, "8,0 (vorläufig)", "8,0"),
    ({"assessment": FULL}, False, None, None),
])
def test_the_spreadsheet_has_the_short_form_and_leaves_a_withheld_grade_empty(tmp_path, sub, suggest, final, crit):
    row = table(tmp_path, "es-s4-6", sub, suggest)
    assert (row["Endnote"], row["AO1"], row["A1 (BE/10)"]) == (final, crit, 8)


def test_the_spreadsheets_notenspiegel_leaves_out_a_withheld_grade_and_says_so(tmp_path):
    import openpyxl
    cls, a, scale = work("es-s4-6", {"assessment": FULL}, suggest=False)
    ns = openpyxl.load_workbook(export.overview_xlsx(tmp_path / "t.xlsx", cls, a, scale, "de"))["Notenspiegel"]
    rows = [[c.value for c in r] for r in ns.iter_rows(min_row=3)]
    assert not {"7,5", "7.5"} & {r[0] for r in rows} and ["Ø", None] in [r[:2] for r in rows]   # 7.5 is not counted
    assert ["1 Abgabe noch ohne Note (nicht bestätigt)"] == [r[0] for r in rows if r[0] and "ohne Note" in r[0]]


def test_the_class_report_keeps_the_task_points_while_every_grade_is_withheld(tmp_path):
    import docx
    from penpal import classreport
    cls, a, scale = work("es-s4-6", {"assessment": FULL}, suggest=False)
    a["pages"] = []
    text = [p.text for p in docx.Document(classreport.overview_doc(tmp_path / "o.docx", cls, a, scale, "de")).paragraphs]
    assert "1 Abgabe noch ohne Note (nicht bestätigt)" in text
    assert classreport.T["de"]["parts"] in text and "Punkte: alle 1 Abgaben" in text
