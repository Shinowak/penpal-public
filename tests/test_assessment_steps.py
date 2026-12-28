"""The steps of an assessment (#93): how many works the AI has assessed and how many the teacher has confirmed – a
teacher's own grade counts as confirmed. The Notenspiegel shows them as 'KI 2 ✓ · Lehrkraft 1 ✓'; the chat gets the
same numbers. They do not depend on the grade suggestion."""
import json

import pytest

from penpal import chat, grading, scales

TPL = {"blocks": [{"id": "b", "kind": "parts", "parts": [{"id": "A1", "title": "Aufgabe 1", "max": 10},
                                                        {"id": "A2", "title": "Aufgabe 2", "max": 10}]}]}
FULL = {"parts": {"A1": {"points": 8}, "A2": {"points": 7}}}
WORKS = {
    "ai_only": {"assessment": FULL},                                 # AI ✓, teacher –
    "confirmed": {"assessment": FULL, "confirmed": True},            # AI ✓, teacher ✓
    "own_grade": {"final_override": "13"},                           # AI –, teacher ✓ (the teacher's own grade)
    "not_yet": {"transcript": "Text"},                               # AI –, teacher –
}
STUDENTS = [{"id": k, "name": k} for k in WORKS]


@pytest.mark.parametrize("suggest", [True, False])
def test_the_core_counts_what_the_ai_and_the_teacher_have_done(suggest):
    ov = grading.class_overview(TPL, WORKS, STUDENTS, scales.get("de-np15-he", None), suggest)
    assert ov["steps"] == {"ai": 2, "teacher": 2}


def test_the_chat_overview_has_the_same_steps(sandbox):
    cls = {"id": "c1", "name": "S5", "subject": "history", "scale_id": "de-np15-he", "curricula": [], "students": STUDENTS}
    a = {"title": "Test", "template": TPL, "grade_suggestion": False, "submissions": WORKS}
    assert json.loads(chat._tool("overview", {}, a, cls, "de", False))["steps"] == {"ai": 2, "teacher": 2}


@pytest.mark.parametrize("work, steps", [
    ("ai_only", {"ai": True, "teacher": False}),
    ("confirmed", {"ai": True, "teacher": True}),
    ("own_grade", {"ai": False, "teacher": True}),
    ("not_yet", {"ai": False, "teacher": False}),
])
def test_each_submission_carries_its_steps_for_the_pupil_list(work, steps):
    a = {"template": TPL, "grade_suggestion": False}
    assert grading.shown_result(a, WORKS[work], scales.get("de-np15-he", None), "de")["steps"] == steps
