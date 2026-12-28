"""Every part of a work weighted 0 (#64): wherever the grade would stand – the result table, the feedback sheet, the
spreadsheet and the chat – the reason stands instead of an empty field ('Immer informieren')."""
from penpal import grading, scales

ES = scales.get("es-s4-6", None)
TPL = {"blocks": [{"id": "content", "kind": "parts", "weight": 0, "name": {"en": "Content", "de": "Inhalt"},
                   "parts": [{"id": "A1", "title": "Aufgabe 1", "max": 10}]},
                  {"id": "language", "kind": "grades", "weight": 0, "name": {"en": "Language", "de": "Sprache"},
                   "parts": [{"id": "L1", "title": "Sprache"}]}]}
SUB = {"assessment": {"parts": {"A1": {"points": 8}}, "language_scores": {"L1": {"grade": 8}}}, "confirmed": True}
REASON_DE = "Keine Note: alle Teile sind mit 0 gewichtet."


def window(lang, sub=SUB, suggest=True):
    return grading.for_window(sub, grading.compute(TPL, sub["assessment"], ES), ES, suggest, lang)


def test_the_window_shows_the_reason_where_the_grade_would_stand():
    w = window("de")
    assert (w["shown"]["state"], w["shown"]["short"], w["sheet_result"]) == ("no_grade", REASON_DE, REASON_DE)
    assert window("en")["shown"]["short"] == "No grade: every part is weighted 0."


def test_the_teachers_own_grade_still_counts_when_every_part_weighs_0():
    w = window("de", SUB | {"final_override": "7.0"})
    assert w["shown"]["state"] == "teacher"


CLS = {"name": "S5", "subject": "history", "year": "S5", "scale_id": "es-s4-6", "students": [{"id": "s1", "name": "Test Person"}]}
A = {"title": "Test", "template": TPL, "submissions": {"s1": SUB}, "pages": []}


def test_the_feedback_sheet_names_the_reason(tmp_path):
    import docx
    from penpal import export
    d = docx.Document(str(export.feedback_doc(tmp_path / "b.docx", CLS, A, CLS["students"][0], SUB, ES, "de")))
    text = "\n".join([p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells])
    assert REASON_DE in text


def test_the_spreadsheet_names_the_reason_in_the_grade_column(tmp_path):
    import openpyxl
    from penpal import export
    ws = openpyxl.load_workbook(export.overview_xlsx(tmp_path / "t.xlsx", CLS, A, ES, "de")).worksheets[0]
    assert REASON_DE in [c.value for r in ws.iter_rows() for c in r]


def test_the_chat_is_told_the_reason_and_names_no_grade(sandbox):
    from penpal import chat
    cls = CLS | {"id": "c1", "curricula": []}
    a = A | {"submissions": {"s1": SUB | {"transcript": "Text"}}}
    text = chat._tool("pupil_work", {"pupil": "Test Person"}, a, cls, "de", False)
    assert "GRADE: No grade: every part is weighted 0." in text


def test_the_reason_stands_also_while_a_block_is_not_assessed_yet():
    sub = {"assessment": {"parts": {"A1": {"points": 8}}}, "confirmed": True}  # language not assessed yet
    assert window("de", sub)["shown"]["short"] == REASON_DE


def test_the_notenspiegel_names_the_reason_instead_of_no_grades_yet():
    ov = grading.class_overview(TPL, {"s1": SUB}, CLS["students"], ES, lang="de")
    assert ov["n"] == 0 and ov["no_grade_text"] == REASON_DE


def test_the_notenspiegel_sheet_of_the_spreadsheet_names_the_reason_in_german(tmp_path):
    import openpyxl
    from penpal import export
    ws = openpyxl.load_workbook(export.overview_xlsx(tmp_path / "t.xlsx", CLS, A, ES, "de")).worksheets[1]
    assert REASON_DE in [r[0].value for r in ws.iter_rows()]


def test_the_class_report_names_the_reason_in_german(tmp_path):
    import docx
    from penpal import classreport
    d = docx.Document(str(classreport.overview_doc(tmp_path / "k.docx", CLS, A, ES, "de")))
    assert REASON_DE in [p.text for p in d.paragraphs]


def test_the_chat_overview_of_the_class_names_the_reason(sandbox):
    from penpal import chat
    text = chat._tool("overview", {}, A, CLS | {"id": "c1", "curricula": []}, "de", False)
    assert "No grade: every part is weighted 0." in text


def test_with_one_own_grade_of_the_teacher_the_others_are_still_explained():
    subs = {"s1": SUB | {"final_override": "7.0"}, "s2": SUB}
    ov = grading.class_overview(TPL, subs, [{"id": "s1"}, {"id": "s2"}], ES, lang="de")
    assert ov["n"] == 1 and ov["no_grade_text"] == REASON_DE
