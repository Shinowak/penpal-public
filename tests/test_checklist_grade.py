"""The AI's grade (ADR 0015, GLOSSARY 'Note der KI'): what the checklist gives, whatever the teacher set and whether
the grade suggestion is on. The measurements – accuracy 'grade taken', learning 'grade changed' – compare it with
the teacher's grade."""
from penpal import grading, learning, quality, scales

TPL = {"blocks": [{"id": "b", "kind": "parts", "weight": 100, "name": {"en": "C", "de": "I"},
                   "parts": [{"id": "1", "title": "Aufgabe 1", "max": 10}, {"id": "2", "title": "Aufgabe 2", "max": 10}]}]}
FULL = {"parts": {"1": {"points": 8}, "2": {"points": 7}}}  # 15 / 20 → 11 NP
HALF = {"parts": {"1": {"points": 8}}}                      # task 2 missing → 12 NP, provisional
SCALE = scales.get("de-np15-he", None)


def _three_works(suggest=True):
    """Taken as proposed; changed by the teacher (13 instead of 11); provisional and taken (12)."""
    return {"id": "a1", "title": "KA", "template": TPL, "grade_suggestion": suggest, "pages": [], "submissions": {
        "taken": {"confirmed": True, "assessment": FULL},
        "changed": {"confirmed": True, "assessment": FULL, "final_override": "13"},
        "provisional": {"confirmed": True, "assessment": HALF, "final_override": "12"}}}


def test_accuracy_grade_taken_counts_the_ai_grade_against_the_teachers():
    a = _three_works(suggest=False)
    assert quality.marking(a, lambda ass: grading.checklist_grade(TPL, ass, SCALE))["grade"] == {"pct": 67, "n": 3}


def test_learning_notes_a_changed_grade_with_the_ai_grade_beside_it(sandbox):
    a = _three_works(suggest=False)
    cls = {"subject": "history", "scale_id": "de-np15-he", "students": [{"id": k, "name": "Kim"} for k in a["submissions"]]}
    got = {sid: [o for o in learning.observe(a, cls, sid) if o["kind"] == "grade_override"] for sid in a["submissions"]}
    assert [(o["teacher"], o["ai"]) for o in got["changed"]] == [("13", "11")]
    assert got["taken"] == [] and got["provisional"] == []


def test_the_ai_grade_stays_the_ai_grade_whatever_the_teacher_set():
    assert grading.checklist_grade(TPL, FULL, SCALE) == "11"
    assert grading.checklist_grade(TPL, HALF, SCALE) == "12"  # provisional: still the AI's grade of what is assessed


def test_without_an_assessment_there_is_no_ai_grade():
    assert grading.checklist_grade(TPL, None, SCALE) is None
    assert grading.checklist_grade(TPL, {}, SCALE) is None
