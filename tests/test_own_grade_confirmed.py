"""The teacher's own grade is never a proposal (#105): sheet and spreadsheet say 'confirmed' as the Notenspiegel
does (grading.teacher_confirmed, ADR 0015)."""
import docx
import openpyxl

from penpal import export, scales

TPL = {"blocks": [{"id": "b", "kind": "parts", "parts": [{"id": "A1", "title": "Aufgabe 1", "max": 10}]}]}
SUB = {"assessment": {"parts": {"A1": {"points": 5}}}, "final_override": "6.5"}  # own grade, never 'confirmed'
CLS = {"name": "S5", "subject": "history", "year": "S5", "scale_id": "es-s4-6", "students": [{"id": "s1", "name": "Test Person"}]}
A = {"title": "Test", "template": TPL, "submissions": {"s1": SUB}}
ES = scales.get("es-s4-6", None)


def test_the_sheet_does_not_call_the_teachers_own_grade_a_proposal(tmp_path):
    d = docx.Document(str(export.feedback_doc(tmp_path / "b.docx", CLS, A, CLS["students"][0], SUB, ES, "de")))
    assert not any("Vorschlag" in p.text for p in d.paragraphs)


def test_the_spreadsheet_counts_the_teachers_own_grade_as_confirmed(tmp_path):
    ws = openpyxl.load_workbook(export.overview_xlsx(tmp_path / "t.xlsx", CLS, A, ES, "de")).worksheets[0]
    assert [c.value for c in ws[3]][-1] == "ja"
