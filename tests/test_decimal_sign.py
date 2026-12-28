"""One spelling per language (#78, the teacher's rule of 2026-12-01): every number and every grade label is written
with a point in English and with a comma in German – in the window, on the feedback sheet and in the spreadsheet.
The core writes it (ADR 0015), the window and the sheet only show it."""
from penpal import grading, scales

ES = scales.get("es-s4-6", None)


def test_a_grade_label_has_a_comma_in_german_and_a_point_in_english():
    grade = {"label": "8.5", "letter": "B", "band": "Very good", "band_de": "Sehr gut"}
    assert grading.grade_text(grade, ES, "de") == "8,5"
    assert grading.grade_text(grade, ES, "de", long=True) == "8,5 – Sehr gut"
    assert grading.grade_text(grade, ES, "en") == "8.5"


def overview(lang):
    tpl = {"blocks": [{"id": "b1", "kind": "parts", "parts": [{"id": "A1", "max": 10}]}]}
    sub = lambda pts: {"assessment": {"parts": {"A1": {"points": pts, "checks": []}}}, "confirmed": True}
    return grading.class_overview(tpl, {"s1": sub(8.5), "s2": sub(4.5)}, [{"id": "s1"}, {"id": "s2"}], ES, lang=lang)


def test_the_notenspiegel_writes_best_weakest_and_its_columns_in_the_spelling_of_the_language():
    de, en = overview("de"), overview("en")
    assert (de["best_text"], de["weakest_text"]) == ("8,5", "4,5")
    assert (en["best_text"], en["weakest_text"]) == ("8.5", "4.5")
    assert dict(de["distribution"])["8.5"]["text"] == "8,5"
    assert dict(en["distribution"])["8.5"]["text"] == "8.5"


TPL = {"blocks": [{"id": "b", "kind": "parts", "parts": [{"id": "A1", "title": "Aufgabe 1", "max": 10, "criteria": ["1"]}]}],
       "criteria": [{"id": "1", "code": {"en": "AO1"}, "name": {"en": "Knowledge"}}]}
SUB = {"assessment": {"parts": {"A1": {"points": 8.5}}}, "confirmed": True}
CLS = {"name": "S5", "subject": "history", "year": "S5", "scale_id": "es-s4-6",
       "students": [{"id": "s1", "name": "Test Person"}]}


def sheet_text(tmp_path, lang):
    import docx
    from penpal import export
    a = {"title": "Test", "template": TPL, "submissions": {"s1": SUB}}
    d = docx.Document(str(export.feedback_doc(tmp_path / f"{lang}.docx", CLS, a, CLS["students"][0], SUB, ES, lang)))
    return "\n".join([p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells])


def test_the_feedback_sheet_writes_points_and_grade_in_the_spelling_of_the_language(tmp_path):
    de, en = sheet_text(tmp_path, "de"), sheet_text(tmp_path, "en")
    assert "8,5 / 10" in de and "8.5 / 10" not in de
    assert "8.5 / 10" in en and "8,5 / 10" not in en


def test_the_notenspiegel_sheet_of_the_spreadsheet_writes_the_grades_in_the_spelling_of_the_language(tmp_path):
    import openpyxl
    from penpal import export
    a = {"title": "Test", "template": TPL, "submissions": {"s1": SUB}}
    for lang, want in (("de", "8,5"), ("en", "8.5")):
        ws = openpyxl.load_workbook(export.overview_xlsx(tmp_path / f"{lang}.xlsx", CLS, a, ES, lang)).worksheets[1]
        assert want in [r[0].value for r in ws.iter_rows()], lang


def test_to_the_next_grade_is_written_by_the_core_for_window_and_sheet():
    uni = scales.get("de-uni", None)  # university grades 1.0, 1.3, 1.7 …: a label with a point
    sub = {"assessment": {"parts": {"A1": {"points": 8.5}}}, "confirmed": True}
    res = grading.compute(TPL, sub["assessment"], uni)
    de, en = (grading.for_window(sub, res, uni, True, lang)["next_grade"] for lang in ("de", "en"))
    assert "," in de["text"] and "." in en["text"] and de["text"].replace(",", ".") == en["text"]
    assert de["points_text"] == en["points_text"].replace(".", ",")


def test_text_that_is_no_number_keeps_its_points():
    assert grading.num_text("n. b.", "de") == "n. b."
    assert grading.num_text(27.5, "de") == "27,5" and grading.num_text(27.5, "en") == "27.5"


def test_the_teachers_own_grade_is_written_in_the_spelling_of_the_language_too():
    sub = {"assessment": {"parts": {"A1": {"points": 8}}}, "final_override": "8.5"}
    res = grading.compute(TPL, sub["assessment"], ES)
    assert grading.shown_grade(sub, res, ES, True, "de")["short"] == "8,5"
    assert grading.shown_grade(sub, res, ES, True, "en")["short"] == "8.5"
